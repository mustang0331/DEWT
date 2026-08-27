# Setup notes

Reference commands for bringing the three boards up. Replace `<user>` and
`<jetson-host>` with your own SSH user and the Jetson's hostname or IP.

## 1. Jetson — Python environment

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Check that PyTorch sees the GPU:

```bash
python3 -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

The first run of the tracker exports the YOLO model to a TensorRT `.engine` file.
That takes a few minutes and only happens once.

## 2. Jetson — serial permissions

The tracker talks to the Nano ESP32 over USB serial and to the Raspberry Pi over UART.

```bash
ls /dev/tty*                        # find the ports
sudo usermod -aG dialout $USER      # then log out and back in
screen /dev/ttyTHS1 115200          # manual UART test
```

Default ports are set in `v12/config.py`: `/dev/ttyACM0` for the Nano,
`/dev/ttyTHS1` for the Pi.

## 3. Raspberry Pi — enable UART

```bash
sudo raspi-config
# Interface Options -> Serial
#   Login shell over serial: NO
#   Serial port hardware:    YES
ls -l /dev/serial0
```

Then run the button/ultrasonic script from `rpi/`.

## 4. Camera checks (Jetson)

```bash
v4l2-ctl --list-devices
v4l2-ctl --list-formats-ext -d /dev/video0
```

If the camera fails to open: `sudo systemctl restart nvargus-daemon`

## 5. Optional — GStreamer video out

Set `ENABLE_GSTREAM_STREAM = True` and point `LAPTOP_IP` at the machine you want to
watch from. On that machine:

```bash
gst-launch-1.0 -v udpsrc port=5000 \
  caps="application/x-rtp, media=video, encoding-name=H264, payload=96" \
  ! rtph264depay ! decodebin ! autovideosink sync=false
```

If nothing arrives, check packets are reaching the port at all:

```bash
gst-launch-1.0 udpsrc port=5000 ! fakesink -v
```

If the pipeline hangs on the Jetson: `killall gst-launch-1.0`

## 6. Deploying from a dev machine

```bash
scp -r * <user>@<jetson-host>:~/dewt/
```

## 7. Order of operations

1. Power the Jetson and the Raspberry Pi.
2. Start the UART receiver on the Pi.
3. Run the tracker on the Jetson.
4. Start the GStreamer receiver on your laptop, if you are using it.

## Monitoring

`sudo -H pip3 install jetson-stats`, then `jtop` for GPU/CPU load.
