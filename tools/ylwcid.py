#!/usr/bin/env python3
"""Replay the Windows WCID / MS-OS 2.0 descriptor handshake against the Yealink pod.

Windows identifies itself to composite devices by fetching a vendor descriptor set that is
announced in the device's BOS descriptor. This tool performs the same two requests via libusb
(no root needed if your udev rules allow the device node):

    GET_DESCRIPTOR string 0xEE          (MS-OS 1.0 "MSFT100" probe; pod STALLs it)
    vendor 0x01, wIndex 0x0007          (MS-OS 2.0 descriptor set; 166 bytes on WPP30)
    vendor 0x01, wIndex 0x0004          (MS-OS 1.0 style, for reference)

Result for the WPP30: interface 2 is declared WinUSB with a DeviceInterfaceGUID, which is how
Windows auto-installs WinUSB and why the Yealink client needs no driver installation.

NOTE: replaying this inside the 5-second dock-mode window does NOT keep the pod in dock mode.
Kept as a research tool. (Sent before configuration the request does matter: see docs/how-it-works.md.)
"""
import ctypes, binascii, glob, sys

LIB_CANDIDATES = ['libusb-1.0.so.0', '/usr/lib/x86_64-linux-gnu/libusb-1.0.so.0',
                  '/lib/x86_64-linux-gnu/libusb-1.0.so.0']
VID, PID = 0x6993, 0xb090


def load_libusb():
    for p in LIB_CANDIDATES:
        try:
            return ctypes.CDLL(p)
        except OSError:
            continue
    sys.exit("libusb-1.0 not found (install libusb-1.0-0)")


lib = load_libusb()


class DevDesc(ctypes.Structure):
    _fields_ = [('bLength', ctypes.c_uint8), ('bDescriptorType', ctypes.c_uint8),
                ('bcdUSB', ctypes.c_uint16), ('bDeviceClass', ctypes.c_uint8),
                ('bDeviceSubClass', ctypes.c_uint8), ('bDeviceProtocol', ctypes.c_uint8),
                ('bMaxPacketSize0', ctypes.c_uint8), ('idVendor', ctypes.c_uint16),
                ('idProduct', ctypes.c_uint16), ('bcdDevice', ctypes.c_uint16),
                ('iManufacturer', ctypes.c_uint8), ('iProduct', ctypes.c_uint8),
                ('iSerialNumber', ctypes.c_uint8), ('bNumConfigurations', ctypes.c_uint8)]


lib.libusb_init.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
lib.libusb_get_device_list.restype = ctypes.c_ssize_t
lib.libusb_get_device_list.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))]
lib.libusb_get_device_descriptor.argtypes = [ctypes.c_void_p, ctypes.POINTER(DevDesc)]
lib.libusb_open.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
lib.libusb_close.argtypes = [ctypes.c_void_p]
lib.libusb_free_device_list.argtypes = [ctypes.c_void_p, ctypes.c_int]
lib.libusb_control_transfer.argtypes = [ctypes.c_void_p, ctypes.c_uint8, ctypes.c_uint8,
                                        ctypes.c_uint16, ctypes.c_uint16, ctypes.c_char_p,
                                        ctypes.c_uint16, ctypes.c_uint]
lib.libusb_control_transfer.restype = ctypes.c_int
lib.libusb_error_name.argtypes = [ctypes.c_int]
lib.libusb_error_name.restype = ctypes.c_char_p


def errname(rc):
    return lib.libusb_error_name(rc).decode()


def xfer(handle, rtype, req, val, idx, length, timeout=1500):
    buf = ctypes.create_string_buffer(length)
    rc = lib.libusb_control_transfer(handle, rtype, req, val, idx, buf, length, timeout)
    return rc, (b'' if rc < 0 else buf.raw[:rc])


def main():
    ctx = ctypes.c_void_p()
    lib.libusb_init(ctypes.byref(ctx))
    lst = ctypes.POINTER(ctypes.c_void_p)()
    n = lib.libusb_get_device_list(ctx, ctypes.byref(lst))
    handle = None
    for i in range(n):
        d = DevDesc()
        if lib.libusb_get_device_descriptor(lst[i], ctypes.byref(d)) != 0:
            continue
        if d.idVendor == VID and d.idProduct == PID:
            h = ctypes.c_void_p()
            rc = lib.libusb_open(lst[i], ctypes.byref(h))
            if rc == 0:
                handle = h
            else:
                print("open failed:", errname(rc))
            break
    lib.libusb_free_device_list(lst, 1)
    if not handle:
        sys.exit("pod (6993:b090) not found or not openable")

    tests = [
        ('MS-OS 1.0  string 0xEE ("MSFT100")', 0x80, 0x06, 0x03EE, 0x0409, 0x12),
        ('MS-OS 2.0  descriptor set', 0xC0, 0x01, 0x0000, 0x0007, 0x00A6),
        ('vendor 0x01 wIndex=4', 0xC0, 0x01, 0x0000, 0x0004, 0x10),
    ]
    for name, rt, rq, val, idx, ln in tests:
        rc, data = xfer(handle, rt, rq, val, idx, ln)
        if rc < 0:
            print(f"  {name}: {errname(rc)}")
        else:
            print(f"  {name}: OK {rc}B")
            print(f"    {binascii.hexlify(data).decode()}")
    lib.libusb_close(handle)
    lib.libusb_exit(ctx)


if __name__ == '__main__':
    main()
