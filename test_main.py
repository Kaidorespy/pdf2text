import unittest

from main import extract_native_page


class FakePage:
    def __init__(self, page_dict, plain_text="plain extraction"):
        self.page_dict = page_dict
        self.plain_text = plain_text

    def get_text(self, mode=None):
        return self.page_dict if mode == "dict" else self.plain_text


def line(text, direction=(1, 0)):
    return {"dir": direction, "spans": [{"text": text}]}


class WatermarkDetectionTests(unittest.TestCase):
    def test_removes_repeated_diagonal_layer(self):
        watermark = line("CONFIDENTIAL | person@example.com", (0.707, 0.707))
        page = FakePage({"blocks": [
            {"lines": [line("Document heading"), line("Useful body text")]},
            *({"lines": [watermark]} for _ in range(6)),
        ]})

        text, removed = extract_native_page(page, remove_watermarks=True)

        self.assertEqual(text, "Document heading\nUseful body text")
        self.assertEqual(removed, 6)

    def test_preserves_nonrepeated_rotated_text(self):
        page = FakePage({"blocks": [
            {"lines": [line("Body text")]},
            {"lines": [line("Rotated chart label", (0, 1))]},
        ]})

        text, removed = extract_native_page(page, remove_watermarks=True)

        self.assertEqual(text, "plain extraction")
        self.assertEqual(removed, 0)


if __name__ == "__main__":
    unittest.main()
