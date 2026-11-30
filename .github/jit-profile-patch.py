#!/usr/bin/env python3
"""把 iSH JIT 的调优开关写死成编译期默认值。

运行期没法通过环境变量调整（宿主进程的 getenv 是 App 启动时固定下来的），
所以只能按 profile 重新编译，用 JIT_PROFILE 环境变量选择。

profile:
  nosimd  不给 JIT 翻译 SIMD/FP 指令，遇到就回落到 gadget
  nopin   不把 guest 寄存器常驻在 host 寄存器
  noloop  不优化自循环里的寄存器提升
  nolink  块之间不做直接链接（每个块出口走通用分发）
"""
import os
import sys

PATH = "deps/ish/asbestos/guest-arm64/jit.c"
SRC = '''    link_off = env_off("ISH_JIT_LINK");
    loop_off = env_off("ISH_JIT_LOOP");
    simd_on = !env_off("ISH_JIT_SIMD");
    pin_on = !env_off("ISH_JIT_PIN");'''

FORCED = {
    "nosimd": ('simd_on', 'false'),
    "nopin":  ('pin_on', 'false'),
    "noloop": ('loop_off', 'true'),
    "nolink": ('link_off', 'true'),
}


def main():
    profile = os.environ.get("JIT_PROFILE", "default")
    s = open(PATH, encoding="utf-8").read()
    if profile == "default":
        print("profile default: 不改")
        return 0
    if profile not in FORCED:
        print("unknown profile:", profile, file=sys.stderr)
        return 1
    if SRC not in s:
        print("FAIL: 找不到 jit 选项初始化代码", file=sys.stderr)
        return 1
    name, value = FORCED[profile]
    patched = SRC.replace(f'    {name} = ', f'    {name} = {value}; // [tune] forced  /*')
    patched = patched.replace(";\n", ";\n", 1)
    # 简单做法：整块替换成显式赋值 + 注释掉原始行
    lines = SRC.split("\n")
    out = []
    for ln in lines:
        if ln.strip().startswith(f"{name} ="):
            out.append(f'    {name} = {value}; // [tune] {profile}')
        else:
            out.append(ln)
    s = s.replace(SRC, "\n".join(out), 1)
    open(PATH, "w", encoding="utf-8").write(s)
    print(f"profile {profile}: {name} = {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
