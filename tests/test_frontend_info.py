from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


class FrontendInfoHelpTests(unittest.TestCase):
    def test_technical_help_items_have_topics_and_explanations(self):
        template = (ROOT / "frontend/src/app/app.component.html").read_text(encoding="utf-8")
        help_items = re.findall(r"<app-info-tip\b(.*?)>", template, flags=re.DOTALL)

        self.assertGreaterEqual(len(help_items), 7)
        for item in help_items:
            self.assertRegex(item, r'\btopic="[^"]+"')
            self.assertRegex(item, r'\bexplanation="[^"]+"')

    def test_help_triggers_include_the_technical_text_and_icon(self):
        template = (ROOT / "frontend/src/app/app.component.html").read_text(encoding="utf-8")
        help_items = re.findall(r"<app-info-tip\b.*?</app-info-tip>", template, flags=re.DOTALL)

        self.assertGreaterEqual(len(help_items), 7)
        for item in help_items:
            self.assertIn("infoTrigger", item)

    def test_help_supports_hover_focus_touch_and_stays_in_flow(self):
        component = (ROOT / "frontend/src/app/info-tip.component.ts").read_text(encoding="utf-8")
        styles = (ROOT / "frontend/src/app/info-tip.component.css").read_text(encoding="utf-8")
        layout = (ROOT / "frontend/src/styles.css").read_text(encoding="utf-8")

        self.assertIn("(pointerenter)", component)
        self.assertIn("(focusin)", component)
        self.assertIn("togglePinned", component)
        self.assertIn('role="tooltip"', component)
        self.assertIn("[attr.aria-expanded]", component)
        self.assertIn("[attr.aria-label]", component)
        self.assertIn('aria-hidden="true"', component)
        self.assertIn(":focus-visible", styles)
        self.assertIn("width: 1.2em", styles)
        self.assertIn("font-size: 1em", styles)
        self.assertIn("display: block", styles)
        self.assertIn("max-width: 100%", styles)
        self.assertNotRegex(styles, r"position:\s*(absolute|fixed)")
        self.assertRegex(layout, r"\.settings\s*\{[^}]*min-width:\s*0")


if __name__ == "__main__":
    unittest.main()
