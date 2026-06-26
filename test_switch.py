import socket, select, threading, time, os, subprocess

def switcher():
    s_in = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s_in.bind(('127.0.0.1', 10000))
    s_out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    
    print("Switcher started")
    while True:
        data, _ = s_in.recvfrom(65536)
        s_out.sendto(data, ('127.0.0.1', 10002))

threading.Thread(target=switcher, daemon=True).start()

p1 = subprocess.Popen("ffmpeg -hide_banner -loglevel warning -re -f lavfi -i color=c=red:s=640x360:r=30 -c:v libx264 -preset ultrafast -f mpegts udp://127.0.0.1:10000?pkt_size=1316", shell=True)
time.sleep(1)
p2 = subprocess.Popen("ffmpeg -hide_banner -loglevel info -use_wallclock_as_timestamps 1 -i udp://127.0.0.1:10002?timeout=1000000 -c copy -y test.flv", shell=True)

time.sleep(5)
p1.kill()
p2.kill()
