"""Load the built DLL without SKSE and verify its diagnostic export is inert."""

import ctypes
import sys


def main():
    library = ctypes.WinDLL(sys.argv[1])
    copy = library.LP_CopyActorReadbackV1
    copy.argtypes = (ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32)
    copy.restype = ctypes.c_uint32
    size = 168
    sentinel = bytes([0xA5]) * size
    storage = (ctypes.c_uint8 * size).from_buffer_copy(sentinel)
    for actor, pointer, length in ((0, storage, size), (0x14, None, size),
                                   (0x14, storage, size - 1), (0x14, storage, size + 1), (0x14, storage, size)):
        if copy(actor, pointer, length) != 0 or bytes(storage) != sentinel:
            raise RuntimeError(f"Uninitialized readback wrote output for actor={actor}, bytes={length}")


if __name__ == "__main__":
    main()
