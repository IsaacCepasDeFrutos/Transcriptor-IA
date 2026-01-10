# Archivos que ya están en el repositorio pero deberían ser removidos

# Para limpiar archivos rastreados que ahora están en .gitignore:
git rm --cached ffmpeg/ -r
git rm --cached venv/ -r
git rm --cached dist/ -r
git rm --cached build/ -r
git rm --cached __pycache__/ -r
git rm --cached *.log
git rm --cached user_config.json
git rm --cached "Transcriptor IA.lnk"
git rm --cached TranscriptorIA.spec
git rm --cached compile_deprecated.ps1
git rm --cached README_OLD.md
git rm --cached README_PROYECTO.md
git rm --cached README_COMPILACION.md
git rm --cached test_paths.py
git rm --cached .env
git commit -m "chore: limpiar archivos que no deben estar en git"
git push
