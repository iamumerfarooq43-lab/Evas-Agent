import unittest

from speech.speaker import detect_language


class DetectLanguageTests(unittest.TestCase):
    def test_picks_voice_from_script(self) -> None:
        self.assertEqual(detect_language("جی ہاں، میں آپ کو سن سکتا ہوں۔"), "ur")
        self.assertEqual(detect_language("नमस्ते, आप कैसे हैं?"), "hi")
        self.assertEqual(detect_language("Yes, I can hear you."), "en")
        self.assertEqual(detect_language("Sure! آپ کیسے ہیں؟ I am fine."), "ur")

    def test_explicit_language_is_kept(self) -> None:
        self.assertEqual(detect_language("Bonjour", "fr"), "fr")
        self.assertEqual(detect_language("12345"), "en")


if __name__ == "__main__":
    unittest.main()
