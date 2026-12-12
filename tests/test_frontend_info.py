from pathlib import Path
import re
import unittest

from ui.web import ALLOWED_EXTENSIONS


ROOT = Path(__file__).resolve().parents[1]


class FrontendInfoHelpTests(unittest.TestCase):
    def test_technical_help_items_have_topics_and_explanations(self):
        template = (ROOT / "frontend/src/app/app.component.html").read_text(encoding="utf-8")
        help_items = re.findall(r"<app-info-tip\b(.*?)>", template, flags=re.DOTALL)

        self.assertGreaterEqual(len(help_items), 7)
        for item in help_items:
            self.assertRegex(item, r'\[topic\]="[^"]+"')
            self.assertRegex(item, r'\[explanation\]="[^"]+"')

    def test_help_triggers_include_the_technical_text_and_icon(self):
        template = (ROOT / "frontend/src/app/app.component.html").read_text(encoding="utf-8")
        help_items = re.findall(r"<app-info-tip\b.*?</app-info-tip>", template, flags=re.DOTALL)

        self.assertGreaterEqual(len(help_items), 7)
        for item in help_items:
            self.assertIn("infoTrigger", item)

    def test_help_supports_hover_focus_touch_and_uses_a_bounded_overlay(self):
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
        self.assertRegex(styles, r"position:\s*fixed")
        self.assertRegex(styles, r"z-index:\s*\d+")
        self.assertIn("max-width: calc(100vw - 1rem)", styles)
        self.assertIn("max-height: calc(100vh - 1rem)", styles)
        self.assertIn("margin: 0", styles)
        self.assertIn("window.innerWidth", component)
        self.assertIn("window.innerHeight", component)
        self.assertRegex(layout, r"\.settings\s*\{[^}]*min-width:\s*0")

    def test_folder_picker_filters_media_and_preserves_relative_paths(self):
        template = (ROOT / "frontend/src/app/app.component.html").read_text(encoding="utf-8")
        component = (ROOT / "frontend/src/app/app.component.ts").read_text(encoding="utf-8")
        api = (ROOT / "frontend/src/app/transcription-api.service.ts").read_text(encoding="utf-8")

        self.assertIn("Añadir carpeta", template)
        self.assertIn("webkitdirectory", template)
        self.assertIn("(change)=\"onFolderSelection($event)\"", template)
        self.assertIn("skippedFileCount", template)
        self.assertIn("MEDIA_EXTENSIONS", component)
        self.assertIn("onFolderSelection", component)
        self.assertIn("folderSelectionEmpty", component)
        self.assertIn("No se encontraron archivos en la carpeta seleccionada", component)
        self.assertIn("file.webkitRelativePath", api)
        self.assertIn("X-Relative-Path", api)
        extension_block = re.search(
            r"const MEDIA_EXTENSIONS = new Set\(\[(.*?)\]\);",
            component,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(extension_block)
        frontend_extensions = set(re.findall(r"'([^']+)'", extension_block.group(1)))
        self.assertEqual(frontend_extensions, {extension.removeprefix(".") for extension in ALLOWED_EXTENSIONS})


if __name__ == "__main__":
    unittest.main()
