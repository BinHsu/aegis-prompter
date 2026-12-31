"""One independent PortAudio interpreter per live track, with no model or UI imports."""
from multiprocessing.connection import Connection
import queue
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

from audio_devices import resolve_input_device

# Same 90 s bound as the VAD queue. Only the sender may wait for the UI process.
BUFFER_BLOCKS = 3000
# Stop can arrive while the reader is several seconds behind the sender.
STOP_TIMEOUT = 10
FLAGS = ("input_overflow", "input_underflow", "output_overflow", "output_underflow",
         "priming_output")


def serve(channel):
    import sounddevice as sd

    name, rate, size = channel.recv()
    index, resolved = resolve_input_device(name)
    if index is None:
        channel.send(None)
        return

    blocks = queue.Queue(maxsize=BUFFER_BLOCKS)
    dropped = 0

    def capture(data, frames, timing, status):
        # Copy before PortAudio reuses the buffer. macOS Python 3.12 uses the same
        # monotonic clock across processes, so the player can mark its window later.
        nonlocal dropped
        arrival = time.monotonic()
        flags = {key: True for key in FLAGS if getattr(status, key, False)} if status else {}
        try:
            blocks.put_nowait((arrival, timing.inputBufferAdcTime, flags, frames, bytes(data)))
        except queue.Full:
            dropped += 1

    with sd.RawInputStream(device=index, channels=1, samplerate=rate, blocksize=size,
                           dtype="float32", callback=capture) as stream:
        channel.send((index, resolved))
        reported = 0
        while not channel.poll():
            # Only the sender touches the socket. Report overflow before Stop.
            total = dropped
            if total > reported:
                channel.send({"drops": total - reported})
                reported = total
            try:
                channel.send(blocks.get(timeout=0.1))
            except queue.Empty:
                if not stream.active:
                    raise RuntimeError("Audio stream stopped unexpectedly")
        # Parent exit also makes poll readable. EOF unwinds the stream immediately.
        channel.recv()
    # No more callbacks. Send every accepted block before reporting the final loss.
    while not blocks.empty():
        channel.send(blocks.get_nowait())
    channel.send(dropped - reported)


class LiveInput:
    """The child and parent alone own the two ends of an anonymous local socket."""

    def __init__(self, consume, report_loss):
        self.consume = consume
        self.report_loss = report_loss
        self.reader = None
        self.process = None
        self.channel = None

    def start(self, name, rate, size):
        # A fresh interpreter avoids forking a running Metal runtime or re-executing
        # the Streamlit entry point as multiprocessing spawn can do.
        parent, child = socket.socketpair()
        self.channel = Connection(parent.detach())
        try:
            with child:
                fd = child.fileno()
                self.process = subprocess.Popen(
                    [sys.executable, __file__, str(fd)], pass_fds=(fd,))
            self.channel.send((name, rate, size))
            if not self.channel.poll(15):
                raise TimeoutError("Timed out opening audio input")
            try:
                device = self.channel.recv()
            except EOFError as exc:
                raise RuntimeError("Audio worker exited before opening input") from exc
            if isinstance(device, dict):
                raise RuntimeError(device["error"])
            if device is None:
                self.close()
                return None, ""
            self.reader = threading.Thread(target=self._receive, daemon=True,
                                           name="capture-reader")
            self.reader.start()
            return device
        except BaseException:
            self.close()
            raise

    def _receive(self):
        try:
            while True:
                packet = self.channel.recv()
                if isinstance(packet, dict):
                    if "error" in packet:
                        self.report_loss(None)
                        return
                    self.report_loss(packet["drops"])
                    continue
                if isinstance(packet, int):
                    if packet:
                        self.report_loss(packet)
                    return
                arrival, adc, flags, frames, data = packet
                self.consume(data, frames, SimpleNamespace(inputBufferAdcTime=adc),
                             SimpleNamespace(**flags) if flags else None, arrival)
        except Exception:
            self.report_loss(None)
            self.channel.close()

    def close(self):
        if self.channel is None or self.channel.closed and self.process is None:
            return
        if self.reader and self.reader.is_alive():
            try:
                self.channel.send("stop")
            except OSError:
                pass
        # Keep the reader draining while the child exits. Closing the socket
        # first can lose the final packets or strand a thread in recv().
        if self.process is not None:
            try:
                self.process.wait(timeout=STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:
                    self.process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=1)
                # A live reader reports the missing final packet on EOF.
                if not self.reader:
                    self.report_loss(None)
            self.process = None
        if self.reader:
            self.reader.join(timeout=STOP_TIMEOUT)
            if self.reader.is_alive():
                self.report_loss(None)
        self.channel.close()


if __name__ == "__main__":
    with Connection(int(sys.argv[1])) as link:
        try:
            serve(link)
        except (EOFError, BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            # Send text, never an exception object requiring the driver's
            # classes or native state to be reconstructed in the UI process.
            try:
                link.send({"error": f"{type(exc).__name__}: {exc}"})
            except OSError:
                pass
