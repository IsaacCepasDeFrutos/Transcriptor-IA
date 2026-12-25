import importlib.util
import subprocess
import unittest
import warnings
from types import SimpleNamespace
from unittest.mock import patch

from transcribe import device
from transcribe.device import DeviceInfo, normalize_preference, parse_nvidia_smi, select_device

RTX_5070 = {
    "name": "NVIDIA GeForce RTX 5070 Laptop GPU",
    "memory_mb": 8151,
    "compute_capability": "12.0",
    "driver_version": "620.73.04",
}


class FakeTensor:
    def __init__(self, size, fill):
        self.size, self.fill = size, fill

    def __matmul__(self, other):
        return FakeTensor(self.size, self.fill * other.fill * self.size)

    def sum(self):
        return SimpleNamespace(item=lambda: self.size * self.size * self.fill)


class FakeTorch:
    """PyTorch simulado: solo lo que usa transcribe.device, sin GPU ni red."""

    def __init__(self, version="2.16.0+cu132", cuda="13.2", cuda_available=False, cuda_error=None,
                 cuda_warning=None, mps_built=False, mps_available=False, mps_error=None):
        self.__version__ = version
        self.version = SimpleNamespace(cuda=cuda, hip=None)
        self.devices_used = []
        self._cuda_error, self._cuda_warning, self._mps_error = cuda_error, cuda_warning, mps_error
        properties = SimpleNamespace(major=12, minor=0, total_memory=8 * 1024**3)
        self.cuda = SimpleNamespace(
            is_available=lambda: cuda_available,
            device_count=lambda: 1 if cuda_available else 0,
            get_device_name=lambda index: RTX_5070["name"],
            get_device_properties=lambda index: properties,
            synchronize=lambda target=None: None,
        )
        mps = SimpleNamespace(is_built=lambda: mps_built, is_available=lambda: mps_available)
        self.backends = SimpleNamespace(mps=mps)
        self.mps = SimpleNamespace(synchronize=lambda: None, recommended_max_memory=lambda: 16 * 1024**3)

    def ones(self, shape, device="cpu"):
        self.devices_used.append(device)
        if device.startswith("cuda"):
            if self._cuda_warning:
                warnings.warn(self._cuda_warning, UserWarning)
            if self._cuda_error:
                raise RuntimeError(self._cuda_error)
        if device == "mps" and self._mps_error:
            raise RuntimeError(self._mps_error)
        return FakeTensor(shape[0], 1.0)


def select(torch, preference="auto", gpus=(), platform_name="linux", machine="x86_64", whisper_error=None):
    with patch.object(device, "_import_torch", return_value=torch), \
            patch.object(device, "query_nvidia_gpus", return_value=list(gpus)), \
            patch.object(device, "_probe_whisper", return_value=whisper_error) as whisper_probe, \
            patch.object(device.sys, "platform", platform_name), \
            patch.object(device.platform, "machine", return_value=machine), \
            patch.object(device.platform, "mac_ver", return_value=("14.6", ("", "", ""), "")):
        info = select_device(preference)
    return info, whisper_probe


class DeviceSelectionTests(unittest.TestCase):
    def test_working_cuda_is_selected_after_a_real_operation(self):
        torch = FakeTorch(cuda_available=True)
        info, _ = select(torch, gpus=[RTX_5070])
        self.assertEqual(
            (info.type, info.torch_device, info.name, info.memory_mb, info.compute_capability),
            ("cuda", "cuda", RTX_5070["name"], 8192, "12.0"),
        )
        self.assertEqual(info.warnings, ())
        self.assertEqual(torch.devices_used, ["cuda:0"])

    def test_cuda_failing_the_probe_falls_back_to_cpu_with_actionable_warning(self):
        torch = FakeTorch(cuda_available=True, cuda_error="CUDA error: no kernel image is available for execution")
        info, _ = select(torch, gpus=[RTX_5070])
        self.assertEqual(info.type, "cpu")
        self.assertIn("no ha superado la prueba", info.reason)
        self.assertEqual(len(info.warnings), 1)
        self.assertIn("no kernel image", info.warnings[0])
        self.assertIn("INSTALAR", info.warnings[0])

    def test_incompatible_architecture_warning_counts_as_failure(self):
        torch = FakeTorch(
            version="2.6.0+cu124", cuda="12.4", cuda_available=True,
            cuda_warning="NVIDIA GeForce RTX 5070 with CUDA capability sm_120 is not compatible with the "
                         "current PyTorch installation.",
        )
        info, _ = select(torch, gpus=[RTX_5070])
        self.assertEqual(info.type, "cpu")
        self.assertIn("sm_120 is not compatible", info.warnings[0])

    def test_unrelated_warnings_do_not_disable_cuda(self):
        torch = FakeTorch(cuda_available=True, cuda_warning="TypedStorage is deprecated")
        self.assertEqual(select(torch)[0].type, "cuda")

    def test_mps_is_selected_on_apple_silicon_after_whisper_probe(self):
        torch = FakeTorch(version="2.16.0", cuda=None, mps_built=True, mps_available=True)
        info, whisper_probe = select(torch, platform_name="darwin", machine="arm64")
        self.assertEqual((info.type, info.memory_mb, info.warnings), ("mps", 16384, ()))
        whisper_probe.assert_called_once_with(torch, "mps")

    def test_whisper_failing_on_mps_falls_back_to_cpu(self):
        torch = FakeTorch(version="2.16.0", cuda=None, mps_built=True, mps_available=True)
        info, _ = select(torch, platform_name="darwin", machine="arm64",
                         whisper_error="Could not run 'aten::_sparse_coo_tensor' with arguments from the 'SparseMPS' backend")
        self.assertEqual(info.type, "cpu")
        self.assertIn("Whisper falla en MPS", info.warnings[0])
        self.assertIn("SparseMPS", info.warnings[0])

    def test_unavailable_mps_on_apple_silicon_explains_macos_requirement(self):
        torch = FakeTorch(version="2.16.0", cuda=None, mps_built=True, mps_available=False)
        info, _ = select(torch, platform_name="darwin", machine="arm64")
        self.assertEqual(info.type, "cpu")
        self.assertIn("macOS 15", info.warnings[0])
        self.assertIn("14.6", info.warnings[0])

    def test_cpu_only_pytorch_with_nvidia_gpu_explains_how_to_get_cuda(self):
        torch = FakeTorch(version="2.15.0+cpu", cuda=None)
        info, _ = select(torch, gpus=[RTX_5070])
        self.assertEqual(info.type, "cpu")
        self.assertIn("solo para CPU", info.reason)
        self.assertEqual(len(info.warnings), 1)
        for text in (RTX_5070["name"], "2.15.0+cpu", "INSTALAR.sh", "INSTALAR.bat", "CUDA"):
            self.assertIn(text, info.warnings[0])

    def test_cpu_only_pytorch_without_gpu_is_silent(self):
        info, _ = select(FakeTorch(version="2.15.0+cpu", cuda=None))
        self.assertEqual((info.type, info.warnings), ("cpu", ()))

    def test_cuda_build_with_unreachable_driver_suggests_updating_it(self):
        info, _ = select(FakeTorch(cuda_available=False), gpus=[RTX_5070])
        self.assertEqual(info.type, "cpu")
        self.assertIn("driver NVIDIA", info.warnings[0])

    def test_forced_cpu_preference_never_touches_the_accelerator(self):
        with patch.object(device, "_import_torch") as import_torch:
            info = select_device("cpu")
        import_torch.assert_not_called()
        self.assertEqual((info.type, info.preference, info.warnings), ("cpu", "cpu", ()))

    def test_gpu_preference_without_gpu_warns(self):
        info, _ = select(FakeTorch(version="2.15.0+cpu", cuda=None), preference="gpu")
        self.assertEqual(info.type, "cpu")
        self.assertIn("Se pidió usar la GPU", info.warnings[0])

    def test_legacy_values_and_invalid_preference(self):
        self.assertEqual(normalize_preference(" CUDA:1 "), ("cuda", 1))
        self.assertEqual(normalize_preference(None), ("auto", 0))
        info, _ = select(FakeTorch(cuda_available=True), preference="tpu")
        self.assertEqual(info.type, "cuda")
        self.assertIn("no es válida", info.warnings[0])

    def test_missing_pytorch_falls_back_to_cpu(self):
        info, _ = select(None)
        self.assertEqual(info.type, "cpu")
        self.assertIn("INSTALAR", info.warnings[0])


class NvidiaSmiTests(unittest.TestCase):
    def test_parses_headers_of_several_driver_generations(self):
        cases = {
            "| NVIDIA-SMI 550.54.14   Driver Version: 550.54.14   CUDA Version: 12.4     |": ("550.54.14", "12.4"),
            "| NVIDIA-SMI 570.86.15   Driver Version: 570.86.15   CUDA Version: 12.8     |": ("570.86.15", "12.8"),
            "| NVIDIA-SMI 620.73.04   KMD Version: 620.73.04   CUDA UMD Version: 13.5     |": ("620.73.04", "13.5"),
            "CUDA UMD Version                  : 13.5\nKMD Version                       : 620.73.04": ("620.73.04", "13.5"),
            "| NVIDIA-SMI 700.10.01   Runtime: desconocido |": (None, None),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                parsed = parse_nvidia_smi(text)
                self.assertEqual((parsed["driver_version"], parsed["cuda_version"]), expected)

    def test_query_reads_gpus_and_ignores_failures(self):
        output = "NVIDIA GeForce RTX 5070 Laptop GPU, 8151, 12.0, 620.73.04\n"
        with patch.object(device.shutil, "which", return_value="/usr/bin/nvidia-smi"), \
                patch.object(device.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, output, "")):
            self.assertEqual(device.query_nvidia_gpus(), [RTX_5070])
        failure = subprocess.CompletedProcess([], 9, "", "NVIDIA-SMI has failed")
        with patch.object(device.shutil, "which", return_value="/usr/bin/nvidia-smi"), \
                patch.object(device.subprocess, "run", return_value=failure):
            self.assertEqual(device.query_nvidia_gpus(), [])
        with patch.object(device.shutil, "which", return_value=None):
            self.assertEqual(device.query_nvidia_gpus(), [])


class DeviceCliTests(unittest.TestCase):
    def check(self, info):
        with patch.object(device, "select_device", return_value=info), patch("builtins.print") as printed:
            code = device.main(["--check"])
        return code, [call.args[0] for call in printed.call_args_list]

    def test_check_reports_unused_gpu_and_accepts_plain_cpu_machines(self):
        unused = DeviceInfo("cpu", "CPU", "PyTorch solo CPU", warnings=("Vuelve a ejecutar INSTALAR",))
        self.assertEqual(self.check(unused), (3, ["DEVICE_FAIL:PyTorch solo CPU", "AVISO:Vuelve a ejecutar INSTALAR"]))
        self.assertEqual(self.check(DeviceInfo("cpu", "CPU", "Sin GPU"))[0], 0)
        self.assertEqual(self.check(DeviceInfo("cuda", "RTX", "ok"))[1], ["DEVICE_OK:cuda:RTX"])


class AppConfigTests(unittest.TestCase):
    def test_auto_device_delegates_and_keeps_returning_a_device_string(self):
        import app_config

        info = DeviceInfo("mps", "GPU de Apple Silicon (MPS)", "verificada", warnings=("aviso",))
        with patch.object(app_config, "DEVICE_INFO", app_config.DEVICE_INFO), \
                patch("transcribe.device.select_device", return_value=info) as selected, \
                self.assertLogs("app_config", level="WARNING") as logs:
            self.assertEqual(app_config._auto_device(), "mps")
            self.assertIs(app_config.DEVICE_INFO, info)
        selected.assert_called_once_with("auto")
        self.assertIn("aviso", logs.output[0])


@unittest.skipUnless(importlib.util.find_spec("whisper") and importlib.util.find_spec("torch"), "Whisper no instalado")
class WhisperProbeTests(unittest.TestCase):
    def test_probe_runs_a_tiny_random_whisper_without_downloads(self):
        import torch

        self.assertIsNone(device._probe_whisper(torch, "cpu"))


if __name__ == "__main__":
    unittest.main()
