import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frontend/src/app"


def catalog(language):
    source = (APP / f"locale.{language}.ts").read_text(encoding="utf-8")
    return json.loads(source[source.index("{"):source.rindex("}") + 1])


class FrontendTranslationTests(unittest.TestCase):
    def test_catalog_parity_identifiers_and_placeholders(self):
        es, en = catalog("es"), catalog("en")
        self.assertEqual(es.keys(), en.keys())
        for key in es:
            with self.subTest(key=key):
                self.assertRegex(key, r"^[a-z_]+(?:\.[a-z_]+)+$")
                self.assertEqual(set(re.findall(r"\{(\w+)\}", es[key])),
                                 set(re.findall(r"\{(\w+)\}", en[key])))

    def test_references_use_known_neutral_keys(self):
        keys = catalog("es")
        for path in (APP / "app.component.html", APP / "app.component.ts", APP / "info-tip.component.ts"):
            source = path.read_text(encoding="utf-8")
            for key in re.findall(r"\b(?:t|text|showNotice)\('([^']+)'", source):
                with self.subTest(path=path.name, key=key):
                    self.assertIn(key, keys)
            for key in re.findall(r"'((?:nav|help|workspace|language|theme|connection|app|intro|media|queue|action|job|correction|settings|profile|tooltip|model|style|download|footer|notice|upload|error)\.[a-z_]+)'", source):
                with self.subTest(path=path.name, key=key):
                    self.assertIn(key, keys)

    def test_backend_diagnostics_are_not_translated_as_keys(self):
        template = (APP / "app.component.html").read_text(encoding="utf-8")
        for expression in ("job.message", "job.correction_message", "state.model_download.message", "warning"):
            self.assertIn("{{ " + expression + " }}", template)
            self.assertNotIn("t(" + expression + ")", template)
        self.assertIn("jobStatusLabel(job.status)", template)
        self.assertIn("downloadPhaseLabel(", template)
        self.assertIn("job.message_is_detail !== false", template)
        self.assertIn("job.correction_message_is_detail !== false", template)
        self.assertIn("job.message_is_detail === false", template)
        self.assertIn("job.correction_message_is_detail === false", template)
        self.assertIn('[(ngModel)]="settings.language"', template)
        self.assertIn("translations.setLanguage", template)

    def test_connection_and_issue_link_are_in_sidebar(self):
        template = (APP / "app.component.html").read_text(encoding="utf-8")
        sidebar, header = template.split("</aside>", 1)
        self.assertIn('class="connection"', sidebar)
        self.assertNotIn('class="connection"', header)
        self.assertIn("https://github.com/IsaacCepasDeFrutos/Transcriptor-IA/issues", sidebar)
        self.assertIn('rel="noopener noreferrer"', sidebar)

    def test_correction_status_has_stable_live_region(self):
        template = (APP / "app.component.html").read_text(encoding="utf-8")
        self.assertIn(
            '<strong role="status" aria-live="polite">{{ correctionStatusLabel(job) }}</strong>',
            template,
        )


if __name__ == "__main__":
    unittest.main()
