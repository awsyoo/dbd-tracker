"""Recoverable local native operations. No game process access or network I/O."""
import logging
import multiprocessing
import pickle
import sys
import threading

log = logging.getLogger("dbd_tracker.runtime")
MAX_BUFFER = 128 * 1024 * 1024


class NativeWorker:
    """One persistent spawned child, bounded requests, small pipe messages.

    Large frames stay in anonymous shared memory. A timed-out or crashed child
    is terminated before another request can reuse its buffer.
    """
    def __init__(self, target, name, args=(), *, timeout=3, startup_timeout=8):
        self.target, self.name, self.args = target, name, args
        self.timeout, self.startup_timeout = timeout, startup_timeout
        self.ctx = multiprocessing.get_context("spawn")
        self.lock = threading.Lock()
        self.process = self.conn = self.buffer = None
        self.closed = False

    def _dispose(self):
        conn, process = self.conn, self.process
        self.conn = self.process = self.buffer = None
        if conn is not None:
            conn.close()
        if process is not None:
            if process.is_alive():
                process.terminate()
                process.join(.3)
                if process.is_alive():
                    process.kill()
                    process.join(.3)
            if not process.is_alive():
                process.close()

    def _start(self, capacity):
        self._dispose()
        self.buffer = self.ctx.RawArray("B", capacity)
        parent, child = self.ctx.Pipe()
        process = self.ctx.Process(target=self.target, args=(child, self.buffer, *self.args),
                                   name="dbd-" + self.name, daemon=True)
        try:
            process.start()
        except BaseException:
            parent.close()
            self.buffer = None
            raise
        finally:
            child.close()
        self.conn, self.process = parent, process

    def call(self, message, *, size, decode, data=None, lock_timeout=3):
        if size <= 0 or size > MAX_BUFFER:
            raise ValueError("Native worker buffer size out of range")
        if not self.lock.acquire(timeout=lock_timeout):
            raise TimeoutError(self.name + " queue busy")
        try:
            if self.closed:
                raise RuntimeError("Native worker closed")
            fresh = self.process is None or not self.process.is_alive() or len(self.buffer) < size
            if fresh:
                self._start(max(1024 * 1024, 1 << (size - 1).bit_length()))
            if data is not None:
                memoryview(self.buffer).cast("B")[:len(data)] = data
            try:
                self.conn.send(message)
                if not self.conn.poll(self.startup_timeout if fresh else self.timeout):
                    raise TimeoutError(self.name + " timed out")
                ok, result = self.conn.recv()
            except (EOFError, OSError, TimeoutError) as exc:
                log.warning("%s worker interrupted (%s), restarting on next request", self.name, type(exc).__name__)
                self._dispose()
                raise RuntimeError(self.name + " unavailable; retrying") from exc
            if not ok:
                raise RuntimeError(self.name + " failed: " + result)
            return decode(result, self.buffer)
        finally:
            if self.closed:
                self._dispose()
            self.lock.release()

    def close(self):
        self.closed = True
        if self.lock.acquire(blocking=False):
            try:
                self._dispose()
            finally:
                self.lock.release()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


def ocr_loop(conn, buffer, options):
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR
    from dbd_tracker.performance_monitor import configure_opencv
    configure_opencv()
    engine = RapidOCR(**options)
    while True:
        try:
            shape, dtype, count, kwargs = conn.recv()
        except EOFError:
            return
        try:
            array = np.frombuffer(buffer, dtype=dtype, count=count).reshape(shape).copy()
            boxes=kwargs.pop("recognition_boxes",None)
            if boxes is not None:
                from dbd_tracker.recognition.lobby_lines import recognize_packed
                answer=recognize_packed(engine,array,boxes)
            else:answer=engine(array, **kwargs)
            result = pickle.dumps(answer, protocol=pickle.HIGHEST_PROTOCOL)
            if len(result) > len(buffer):
                raise ValueError("OCR result too large")
            memoryview(buffer).cast("B")[:len(result)] = result
            conn.send((True, len(result)))
        except Exception as exc:
            conn.send((False, type(exc).__name__))


class IsolatedOCR:
    def __init__(self, **kwargs):
        self.worker = NativeWorker(ocr_loop, "ocr", (kwargs,), timeout=8, startup_timeout=20)

    def recognize_packed(self,image,boxes):
        return self(image,recognition_boxes=boxes)

    def __call__(self, image, **kwargs):
        import numpy as np
        array = np.ascontiguousarray(image)
        data = array.tobytes()
        return self.worker.call((array.shape, array.dtype.str, array.size, kwargs),
                                size=max(len(data), 16*1024*1024), data=data,
                                decode=lambda n, buf: pickle.loads(bytes(memoryview(buf).cast("B")[:n])))


def make_ocr(**kwargs):
    if sys.platform == "win32":
        return IsolatedOCR(**kwargs)
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(**kwargs)
