"""Install a mandatory inherited Linux socket filter before either test process."""
import ctypes
import errno
import os
import socket
import stat
import sys


def offline():
    # Reject inherited network endpoints even on stdin/out/err. This launcher
    # runs in a new single-threaded interpreter with close_fds=True.
    for fd in (0, 1, 2):
        if stat.S_ISSOCK(os.fstat(fd).st_mode):
            raise RuntimeError("The test process must use files, pipes or a terminal")
    if len(os.listdir("/proc/self/task")) != 1:
        raise RuntimeError("Apply the offline filter before starting any threads")

    sc = ctypes.CDLL("libseccomp.so.2")
    ctx, uint, number = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int
    sc.seccomp_init.argtypes = [uint]
    sc.seccomp_init.restype = ctx
    sc.seccomp_release.argtypes = [ctx]
    sc.seccomp_release.restype = None
    sc.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    sc.seccomp_rule_add.argtypes = [ctx, uint, number, uint]
    sc.seccomp_load.argtypes = [ctx]
    policy = sc.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not policy:
        raise RuntimeError("Cannot initialize the mandatory offline filter")
    try:
        # x86_64 has individual socket syscalls. Block indirect network I/O
        # through io_uring too. Local pipes and anonymous socketpair are OK.
        for name in ("socket", "connect", "sendto", "sendmsg", "sendmmsg",
                     "io_uring_setup", "io_uring_enter", "io_uring_register"):
            call = sc.seccomp_syscall_resolve_name(name.encode())
            if call < 0 or sc.seccomp_rule_add(policy, 0x50000 | errno.EPERM, call, 0) != 0:
                raise RuntimeError("Cannot prohibit " + name)
        if sc.seccomp_load(policy) != 0:
            raise RuntimeError("Cannot enforce the mandatory offline filter")
    finally:
        sc.seccomp_release(policy)
    # Check enforcement with a local, unbound UNIX socket. No outgoing probe.
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM):
            raise RuntimeError("The offline filter did not take effect")
    except PermissionError as exc:
        if exc.errno != errno.EPERM:
            raise


if __name__ == "__main__":
    offline()
    os.execvp(sys.argv[1], sys.argv[1:])
