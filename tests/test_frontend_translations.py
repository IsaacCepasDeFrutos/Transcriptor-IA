from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frontend/src/app"


class FrontendTranslationTests(unittest.TestCase):
    def test_literal_translation_keys_have_english_entries(self):
        catalog = (APP / "translations.ts").read_text(encoding="utf-8")
        for path in (APP / "app.component.html", APP / "app.component.ts", APP / "info-tip.component.ts"):
            source = path.read_text(encoding="utf-8")
            for key in re.findall(r"\bt\('([^']+)'\)", source):
                with self.subTest(path=path.name, key=key):
                    self.assertIn(f"'{key}':", catalog)

    def test_language_selector_is_separate_from_transcription_language(self):
        template = (APP / "app.component.html").read_text(encoding="utf-8")
        catalog = (APP / "translations.ts").read_text(encoding="utf-8")
        self.assertIn('translations.setLanguage', template)
        self.assertIn('[(ngModel)]="settings.language"', template)
        self.assertIn('🇪🇸 Español', template)
        self.assertIn('🇬🇧 English', template)
        self.assertIn('localStorage.setItem(LANGUAGE_KEY, language)', catalog)
        self.assertIn('document.documentElement.lang = this.language', catalog)

    def test_connection_and_issue_link_are_in_sidebar(self):
        template = (APP / "app.component.html").read_text(encoding="utf-8")
        sidebar, header = template.split("</aside>", 1)
        self.assertIn('class="connection"', sidebar)
        self.assertNotIn('class="connection"', header)
        self.assertIn('https://github.com/IsaacCepasDeFrutos/Transcriptor-IA/issues', sidebar)
        self.assertIn('rel="noopener noreferrer"', sidebar)


if __name__ == "__main__":
    unittest.main()
