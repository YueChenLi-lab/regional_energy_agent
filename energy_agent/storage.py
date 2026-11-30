"""Cross-process, nonblocking local request locks; released on process exit."""
from contextlib import contextmanager
import os
from pathlib import Path


@contextmanager
def file_lock(path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as handle:
        handle.seek(0,2)
        if handle.tell()==0:handle.write(b'0');handle.flush()
        handle.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            raise ValueError('同一请求正在处理中；请保持原ID稍后恢复或重试，未发起重复调用') from None
        try:yield
        finally:
            handle.seek(0)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_UN)


def local_directory(path, *, suffix_budget=0):
    """Use the Win32 extended path form when the generated suffix needs it."""
    directory = Path(path)
    if os.name != "nt":
        return directory
    absolute = os.path.abspath(directory)
    if absolute.startswith("\\\\?\\") or len(absolute) + suffix_budget < 248:
        return directory
    if absolute.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + absolute[2:])
    return Path("\\\\?\\" + absolute)
