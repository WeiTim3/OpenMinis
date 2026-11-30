#!/usr/bin/env python3
"""从 Alpine 官方索引解析 aarch64 包依赖并下载解包。

用途：iSH 的 guest 没有网络栈，没法在 rootfs 里 apk add，所以在 CI 侧把
需要的包（比如 nodejs）连同依赖一起下载、解开到目录里，再交给录制流程。

用法：fetch-alpine-pkgs.py <alpine-version> <pkg-spec> <out-dir> [skip,...]
  例：fetch-alpine-pkgs.py v3.21 nodejs=22.23.5-r0 ./rootfs musl,ca-certificates
"""
import io
import os
import re
import subprocess
import sys
import tarfile
import urllib.request

CDN = "https://dl-cdn.alpinelinux.org/alpine"
REPOS = ("main", "community")


def fetch(url, tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "minis-ci"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as e:      # 网络抖动：重试
            last = e
            print(f"  retry {i+1}/{tries}: {e}", file=sys.stderr)
    raise last


def load_index(ver, repo):
    url = f"{CDN}/{ver}/{repo}/aarch64/APKINDEX.tar.gz"
    raw = fetch(url)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as t:
        for m in t.getmembers():
            if m.name == "APKINDEX":
                data = t.extractfile(m).read().decode("utf-8", "replace")
                break
    out, cur = [], {}
    for line in data.splitlines():
        if not line.strip():
            if cur:
                out.append(cur)
                cur = {}
            continue
        if len(line) > 2 and line[1] == ":":
            cur.setdefault(line[0], []).append(line[2:])
    if cur:
        out.append(cur)
    for p in out:
        p["_repo"] = repo
    return out


def ver_key(v):
    # 用 (是否数字, 值) 保证同类型可比（版本里可能混有 _alpha 这类后缀）
    return [(1, int(x)) if x.isdigit() else (0, x) for x in re.split(r"[.\-_]", v)]


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return 2
    ver, spec, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
    skip = set((sys.argv[4] if len(sys.argv) > 4 else "").split(","))
    skip.discard("")

    name_req, _, ver_req = spec.partition("=")
    pkgs = []
    for repo in REPOS:
        pkgs += load_index(ver, repo)

    by_name = {}
    provides = {}
    for p in pkgs:
        n = p.get("P", [""])[0]
        v = p.get("V", ["0"])[0]
        old = by_name.get(n)
        if old is None or ver_key(v) > ver_key(old.get("V", ["0"])[0]):
            by_name[n] = p
        provs = []
        for line in p.get("p", []):
            provs += line.split()      # p: 一行里可能有多个提供项
        for prov in provs:
            # 形式：so:libfoo.so.1=1  /  cmd:foo=1.2  /  foo
            key = prov.split("=")[0]
            cur = provides.get(key)
            if cur is None or ver_key(v) > ver_key(cur.get("V", ["0"])[0]):
                provides[key] = p

    root = by_name.get(name_req)
    if root is None:
        print(f"找不到包 {name_req}", file=sys.stderr)
        return 1
    if ver_req and root.get("V", [""])[0] != ver_req:
        print(f"版本不符：要 {ver_req}，索引里是 {root.get('V')}", file=sys.stderr)
        return 1

    chosen, todo = {}, [root]
    while todo:
        p = todo.pop()
        n = p.get("P", [""])[0]
        if n in chosen or n in skip:
            continue
        chosen[n] = p
        deps = []
        for line in p.get("D", []):
            deps += line.split()
        for dep in deps:
            target = None
            if ":" in dep.split("=")[0]:
                target = provides.get(dep.split("=")[0])
            else:
                key = re.split(r"[=<>~]", dep)[0]
                target = by_name.get(key) or provides.get(key)
            if target is None:
                print(f"⚠️  {n} 的依赖 {dep} 未解析到", file=sys.stderr)
                continue
            if target.get("P", [""])[0] in chosen or target.get("P", [""])[0] in skip:
                continue
            todo.append(target)

    os.makedirs(outdir, exist_ok=True)
    total = 0
    for n, p in sorted(chosen.items()):
        v = p.get("V", ["?"])[0]
        repo = p["_repo"]
        url = f"{CDN}/{ver}/{repo}/aarch64/{n}-{v}.apk"
        data = fetch(url)
        total += len(data)
        print(f"  {n}-{v} ({len(data)//1024} KB)")
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
            try:
                # Python 3.12+ 默认会拒绝绝对路径符号链接（alpine 的 apk 里有 bin/sh）
                t.extractall(outdir, filter="fully_trusted")
            except TypeError:
                t.extractall(outdir)
    print(f"共 {len(chosen)} 个包，{total//1048576} MB -> {outdir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
