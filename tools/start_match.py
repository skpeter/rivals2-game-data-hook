"""Hold the game's Start key for several frames only on a verified game window."""
import ctypes
import sys
import time

u = ctypes.windll.user32
hwnd = u.FindWindowW(None, "Rivals2  ")
pid = ctypes.c_ulong()
u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
if not hwnd or pid.value != int(sys.argv[1]):
    raise SystemExit("Game window changed")
u.SetForegroundWindow(hwnd)
time.sleep(.2)
if u.GetForegroundWindow() != hwnd:
    raise SystemExit("Game not in focus")
vk = {"start": 13, "accept": 32, "back": 88, "up":38, "down":40, "left":37}[sys.argv[2]]
sc = u.MapVirtualKeyW(vk, 0)
flags = 1 if 37 <= vk <= 40 else 0
u.keybd_event(vk, sc, flags, 0)
try:
    time.sleep(.12)
finally:
    u.keybd_event(vk, sc, flags | 2, 0)
