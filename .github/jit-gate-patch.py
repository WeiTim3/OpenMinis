#!/usr/bin/env python3
"""给 iSH 的 jit.c 装一个「文件闸门」，用于分阶段排查启动崩溃。

默认 JIT 不启用（App 可以正常启动）；只有 /var/minis/.jit_on 存在时才初始化 JIT。
初始化时把 dual-map 的结果写到 /var/minis/jit-status.txt，便于事后判断
是「没有可执行内存权限」还是「JIT 翻译本身崩了」。
"""
import sys

PATH = "deps/ish/asbestos/guest-arm64/jit.c"

GATE_HEAD = '''static void jit_init(void) {
    if (env_off("ISH_JIT"))
        return;
    // [diag-gate] JIT 默认关闭，只有 /var/minis/.jit_on 存在才启用
    if (access("/var/minis/.jit_on", F_OK) != 0) {
        FILE *gf = fopen("/var/minis/jit-status.txt", "w");
        if (gf) {
            fprintf(gf, "gated: off (touch /var/minis/.jit_on to enable)\\n");
            fclose(gf);
        }
        return;
    }'''

GATE_BODY = '''static void jit_init(void) {
    if (env_off("ISH_JIT"))
        return;'''

STATUS = '''    { FILE *f = fopen("/var/minis/jit-status.txt", "w");
      if (f) {
          fprintf(f, "dual=%d have_region=%d images=%d\\n",
                  (int) dual, (int) have_region, (int) aot_nregistered);
          fclose(f);
      } }
    bool have_images = aot_nregistered > 0;'''


def main():
    s = open(PATH, encoding="utf-8").read()
    if "[diag-gate]" in s:
        print("already patched")
        return 0
    if "#include <unistd.h>" not in s:
        s = s.replace("#include <sys/ucontext.h>",
                      "#include <sys/ucontext.h>\n#include <unistd.h>", 1)
    if GATE_BODY not in s:
        print("FAIL: jit_init 头部没匹配上", file=sys.stderr)
        return 1
    s = s.replace(GATE_BODY, GATE_HEAD, 1)
    if "    bool have_images = aot_nregistered > 0;" not in s:
        print("FAIL: have_images 锚点没匹配上", file=sys.stderr)
        return 1
    s = s.replace("    bool have_images = aot_nregistered > 0;", STATUS, 1)
    open(PATH, "w", encoding="utf-8").write(s)
    print("jit.c gated OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
