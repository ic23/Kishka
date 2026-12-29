import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import setup_kashka as setup


DATA = b"abcdefgh"
OV_DATA = b"ijklmnop"
POINTER = b"version https://git-lfs.github.com/spec/v1\n"


def response(data, start=None, total=None):
    stream = io.BytesIO(data)
    stream.status = 200 if start is None else 206
    stream.headers = {}
    if start is not None:
        total = len(data) + start if total is None else total
        stream.headers["Content-Range"] = f"bytes {start}-{total - 1}/{total}"
    return stream


class DownloadTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "config.json").touch()
        self.model = root / "model.safetensors"
        self.model.write_bytes(POINTER)
        self.part = root / "model.safetensors.part"
        ovdir = root / "model-ov-fp32"
        ovdir.mkdir()
        (ovdir / "openvino_model.xml").touch()
        self.ov_model = ovdir / "openvino_model.bin"
        self.ov_model.write_bytes(POINTER)
        self.ov_part = ovdir / "openvino_model.bin.part"
        self.enterContext(patch.multiple(
            setup,
            MODEL=self.model,
            SIZE=len(DATA),
            SHA=hashlib.sha256(DATA).hexdigest(),
            OV_MODEL=self.ov_model,
            OV_SIZE=len(OV_DATA),
            OV_SHA=hashlib.sha256(OV_DATA).hexdigest(),
        ))
        self.open = self.enterContext(patch.object(setup, "urlopen"))

    def test_zip_then_offline(self):
        self.open.side_effect = [response(DATA), response(OV_DATA)]
        setup.ensure_model()
        setup.ensure_model()
        self.assertEqual([call.args[0].full_url for call in self.open.call_args_list],
                         [setup.MODEL_URL, setup.OV_URL])
        self.assertEqual(self.model.read_bytes(), DATA)
        self.assertEqual(self.ov_model.read_bytes(), OV_DATA)

    def test_resume_on_next_launch(self):
        self.open.side_effect = [response(DATA[:3]), TimeoutError(), response(DATA[3:], 3), response(OV_DATA)]
        with self.assertRaises(SystemExit):
            setup.ensure_model()
        self.assertEqual(self.model.read_bytes(), POINTER)
        self.assertEqual(self.part.read_bytes(), DATA[:3])
        self.assertEqual(self.ov_model.read_bytes(), POINTER)
        setup.ensure_model()
        requests = [call.args[0] for call in self.open.call_args_list]
        self.assertEqual([r.full_url for r in requests],
                         [setup.MODEL_URL, setup.HF_MODEL_URL, setup.MODEL_URL, setup.OV_URL])
        self.assertEqual([r.get_header("Range") for r in requests],
                         [None, "bytes=3-", "bytes=3-", None])
        self.assertEqual(self.model.read_bytes(), DATA)
        self.assertEqual(self.ov_model.read_bytes(), OV_DATA)
        self.assertFalse(self.part.exists())
        self.assertFalse(self.ov_part.exists())

    def test_timeout_falls_back_to_hugging_face(self):
        self.open.side_effect = [TimeoutError(), response(DATA), response(OV_DATA)]
        setup.ensure_model()
        requests = [call.args[0] for call in self.open.call_args_list]
        self.assertEqual([r.full_url for r in requests],
                         [setup.MODEL_URL, setup.HF_MODEL_URL, setup.OV_URL])
        self.assertEqual([r.get_header("Range") for r in requests], [None, None, None])
        self.assertEqual(self.model.read_bytes(), DATA)
        self.assertEqual(self.ov_model.read_bytes(), OV_DATA)

    def test_bad_hash_falls_back_to_hugging_face(self):
        self.open.side_effect = [response(b"bad data"), response(DATA), response(OV_DATA)]
        setup.ensure_model()
        self.assertEqual([call.args[0].full_url for call in self.open.call_args_list],
                         [setup.MODEL_URL, setup.HF_MODEL_URL, setup.OV_URL])
        self.assertEqual(self.model.read_bytes(), DATA)
        self.assertEqual(self.ov_model.read_bytes(), OV_DATA)

    def test_openvino_falls_back_to_hugging_face(self):
        self.model.write_bytes(DATA)
        self.open.side_effect = [TimeoutError(), response(OV_DATA)]
        setup.ensure_model()
        self.assertEqual([call.args[0].full_url for call in self.open.call_args_list],
                         [setup.OV_URL, setup.HF_OV_URL])
        self.assertEqual(self.model.read_bytes(), DATA)
        self.assertEqual(self.ov_model.read_bytes(), OV_DATA)

    def test_bad_hash_never_installed(self):
        self.open.side_effect = [response(b"bad data"), response(b"bad data")]
        with self.assertRaises(SystemExit):
            setup.ensure_model()
        self.assertEqual([call.args[0].full_url for call in self.open.call_args_list],
                         [setup.MODEL_URL, setup.HF_MODEL_URL])
        self.assertEqual(self.model.read_bytes(), POINTER)
        self.assertFalse(self.part.exists())
        self.assertEqual(self.ov_model.read_bytes(), POINTER)

    def test_timeout_falls_back_when_range_ignored(self):
        self.part.write_bytes(DATA[:2])
        self.open.side_effect = [TimeoutError(), response(DATA), response(OV_DATA)]
        setup.ensure_model()
        requests = [call.args[0] for call in self.open.call_args_list]
        self.assertEqual([r.full_url for r in requests],
                         [setup.MODEL_URL, setup.HF_MODEL_URL, setup.OV_URL])
        self.assertEqual([r.get_header("Range") for r in requests],
                         ["bytes=2-", "bytes=2-", None])
        self.assertEqual(self.model.read_bytes(), DATA)
        self.assertEqual(self.ov_model.read_bytes(), OV_DATA)

    def test_valid_model_skips_to_openvino(self):
        self.model.write_bytes(DATA)
        self.open.side_effect = [response(OV_DATA)]
        setup.ensure_model()
        self.assertEqual([call.args[0].full_url for call in self.open.call_args_list],
                         [setup.OV_URL])
        self.assertEqual(self.ov_model.read_bytes(), OV_DATA)

    def test_missing_openvino_xml_skips_download(self):
        (self.ov_model.parent / "openvino_model.xml").unlink()
        self.open.side_effect = [response(DATA)]
        setup.ensure_model()
        self.assertEqual(self.model.read_bytes(), DATA)
        self.assertEqual(self.ov_model.read_bytes(), POINTER)
        self.assertEqual(self.open.call_count, 1)
