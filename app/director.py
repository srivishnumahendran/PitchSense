from video_io import SafeVideoWriter, VideoEncodingError  # noqa: F401  (re-export)


class Director:
    @staticmethod
    def make_video_writer(path, fps, size):
        """Return a writer that publishes a verified, browser-playable H.264 MP4.

        See ``video_io.SafeVideoWriter``: frames go to a temporary file and are
        transcoded with FFmpeg (or OpenCV ``avc1`` where FFmpeg is absent).
        Raises ``VideoEncodingError`` if no working encoder is available.
        """
        return SafeVideoWriter(path, fps, size)
