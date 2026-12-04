"""Captura níveis RMS estéreo da entrada de áudio padrão."""
import math
import os
import shutil
import struct
import subprocess
import threading
import time


MIN_DB = -60.0


def amplitude_to_db(amplitude):
    """Converte amplitude linear em dBFS, limitado ao piso do medidor."""
    if amplitude <= 0:
        return MIN_DB
    return max(MIN_DB, 20.0 * math.log10(amplitude))


def db_to_level(db):
    """Normaliza dBFS entre o piso do medidor e 0 dBFS."""
    return max(0.0, min(1.0, (db - MIN_DB) / -MIN_DB))


class AudioMeterUnavailable(RuntimeError):
    pass


class StereoAudioMeter:
    def __init__(self):
        self._levels = (0.0, 0.0)
        self._lock = threading.Lock()
        self._stream = None
        self._process = None
        self._reader = None
        try:
            import sounddevice as sd
            device = sd.query_devices(kind="input")
            channels = min(2, int(device["max_input_channels"]))
            if channels < 1:
                raise AudioMeterUnavailable("a entrada de áudio padrão não tem canais de entrada")
            self._channels = channels
            self._stream = sd.InputStream(
                channels=channels,
                samplerate=int(device["default_samplerate"]),
                blocksize=1024,
                dtype="float32",
                callback=self._on_audio,
            )
        except AudioMeterUnavailable:
            raise
        except Exception as ex:
            self._start_pulse_audio(ex)

    def _start_pulse_audio(self, sounddevice_error):
        parec = shutil.which("parec")
        if not parec:
            raise AudioMeterUnavailable(
                f"{sounddevice_error}; instale PortAudio ou o utilitário parec") from sounddevice_error
        try:
            self._process = subprocess.Popen(
                [parec, "--format=float32le", "--rate=48000", "--channels=2",
                 "--raw", "--latency-msec=50"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
        except OSError as ex:
            raise AudioMeterUnavailable(f"não foi possível iniciar parec: {ex}") from ex
        if self._process.stdout is None:
            raise AudioMeterUnavailable("parec não disponibilizou o fluxo de áudio")
        self._reader = threading.Thread(target=self._read_pulse_audio, daemon=True)

    def _on_audio(self, samples, _frames, _time_info, _status):
        left = math.sqrt(float((samples[:, 0] ** 2).mean()))
        right = math.sqrt(float((samples[:, 1] ** 2).mean())) if self._channels > 1 else left
        with self._lock:
            self._levels = left, right

    def start(self):
        if self._process is not None:
            self._reader.start()
            time.sleep(0.1)
            if self._process.poll() is not None:
                self._reader.join(timeout=1)
                self._process.stdout.close()
                raise AudioMeterUnavailable("parec não conseguiu abrir a entrada de áudio padrão")
            return
        try:
            self._stream.start()
        except Exception as ex:
            raise AudioMeterUnavailable(str(ex)) from ex

    def _read_pulse_audio(self):
        stream = self._process.stdout
        block_bytes = 1024 * 2 * 4
        while True:
            try:
                data = bytearray()
                while len(data) < block_bytes:
                    chunk = os.read(stream.fileno(), block_bytes - len(data))
                    if not chunk:
                        return
                    data.extend(chunk)
            except OSError:
                return
            samples = struct.unpack("<" + "f" * (len(data) // 4), data)
            left = math.sqrt(sum(value * value for value in samples[0::2]) / 1024)
            right = math.sqrt(sum(value * value for value in samples[1::2]) / 1024)
            with self._lock:
                self._levels = left, right

    def levels(self):
        with self._lock:
            return self._levels

    def close(self):
        try:
            if self._process is not None:
                if self._process.poll() is None:
                    self._process.terminate()
                self._process.wait(timeout=2)
                self._reader.join(timeout=2)
                self._process.stdout.close()
            elif self._stream is not None:
                if self._stream.active:
                    self._stream.stop()
                self._stream.close()
        except Exception as ex:
            raise AudioMeterUnavailable(str(ex)) from ex
