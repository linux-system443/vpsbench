"""System information detection for VPSBench."""

import os
import platform
import re
import socket
from dataclasses import dataclass, field

from vpsbench.utils.shell import run_command


@dataclass
class SystemInfo:
    """Comprehensive system information."""
    # CPU
    cpu_model: str = "Unknown"
    cpu_architecture: str = "Unknown"
    cpu_cores: int = 0
    cpu_threads: int = 0
    cpu_frequency_mhz: float = 0.0
    cpu_vendor_id: str = ""

    # Memory
    ram_mb: int = 0
    swap_mb: int = 0

    # OS
    os_name: str = "Unknown"
    kernel_version: str = "Unknown"
    hostname: str = "Unknown"
    uptime: str = "Unknown"
    load_average: str = "Unknown"

    # Disk
    filesystem_type: str = "Unknown"
    disk_info: str = "Unknown"

    # Virtualization
    virtualization_type: str = "Unknown"
    virtualization_provider: str = "Unknown"

    # Network
    network_interfaces: list[str] = field(default_factory=list)
    ipv4: str = "Unknown"
    ipv6: str = "Unknown"

    # Docker
    docker_version: str = "Not installed"

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON output."""
        return {
            "cpu": self.cpu_model,
            "architecture": self.cpu_architecture,
            "cores": self.cpu_cores,
            "threads": self.cpu_threads,
            "frequency_mhz": self.cpu_frequency_mhz,
            "cpu_vendor": self.cpu_vendor_id,
            "ram_mb": self.ram_mb,
            "swap_mb": self.swap_mb,
            "os": self.os_name,
            "kernel": self.kernel_version,
            "hostname": self.hostname,
            "uptime": self.uptime,
            "load_average": self.load_average,
            "filesystem": self.filesystem_type,
            "disk_info": self.disk_info,
            "virtualization": self.virtualization_type,
            "virtualization_provider": self.virtualization_provider,
            "network_interfaces": self.network_interfaces,
            "ipv4": self.ipv4,
            "ipv6": self.ipv6,
            "docker_version": self.docker_version,
        }


def detect_system_info() -> SystemInfo:
    """Detect comprehensive system information."""
    info = SystemInfo()

    # CPU
    _detect_cpu(info)

    # Memory
    _detect_memory(info)

    # OS
    _detect_os(info)

    # Disk
    _detect_disk(info)

    # Virtualization
    _detect_virtualization(info)

    # Network
    _detect_network(info)

    # Docker
    _detect_docker(info)

    return info


def _detect_cpu(info: SystemInfo) -> None:
    """Detect CPU information.

    Uses multiple approaches to get accurate counts:
    1. /proc/cpuinfo for model, vendor, frequency
    2. os.sched_getaffinity() for effective CPU count
    3. os.cpu_count() as fallback for visible CPUs
    4. lscpu for additional details
    """
    info.cpu_architecture = platform.machine()

    # Try /proc/cpuinfo first
    try:
        with open("/proc/cpuinfo") as f:
            cpuinfo = f.read()

        # CPU model
        model_match = re.search(r"model name\s*:\s*(.+)", cpuinfo)
        if model_match:
            info.cpu_model = model_match.group(1).strip()

        # Vendor
        vendor_match = re.search(r"vendor_id\s*:\s*(.+)", cpuinfo)
        if vendor_match:
            info.cpu_vendor_id = vendor_match.group(1).strip()

        # Count logical CPUs using regex (more reliable than string count)
        logical_count = len(re.findall(r"^processor\s*:", cpuinfo, re.MULTILINE))
        if logical_count == 0:
            # Fallback: count newlines before "processor"
            logical_count = cpuinfo.count("\nprocessor")

        info.cpu_threads = logical_count

        # Count unique physical IDs to estimate core count
        # On many VPS, core_id is meaningless (all 0) but physical_id varies
        physical_ids = set()
        core_ids = set()
        for line in cpuinfo.splitlines():
            line = line.strip()
            pid_match = re.match(r"physical id\s*:\s*(\d+)", line)
            cid_match = re.match(r"core id\s*:\s*(\d+)", line)
            if pid_match:
                physical_ids.add(pid_match.group(1))
            if cid_match:
                core_ids.add(cid_match.group(1))

        # Use physical_ids as core count when they exist and differ from core_ids
        # On VPS, physical_ids often represents the actual core allocation
        if physical_ids and len(physical_ids) > 1:
            info.cpu_cores = len(physical_ids)
        elif core_ids and len(core_ids) > 1:
            info.cpu_cores = len(core_ids)
        else:
            # Fallback: on VPS, often logical count = core count
            info.cpu_cores = logical_count

        # Frequency
        freq_match = re.search(r"cpu MHz\s*:\s*([\d.]+)", cpuinfo)
        if freq_match:
            info.cpu_frequency_mhz = float(freq_match.group(1))
    except (OSError, ValueError):
        pass

    # Use sched_getaffinity for the most accurate count of available CPUs
    if hasattr(os, "sched_getaffinity"):
        try:
            affinity_count = len(os.sched_getaffinity(0))
            # Use affinity as threads if it's more restrictive than what we found
            if affinity_count > 0 and affinity_count < info.cpu_threads:
                info.cpu_threads = affinity_count
            # Also use it for cores if our detection was wrong
            if affinity_count > 0 and info.cpu_cores > affinity_count:
                info.cpu_cores = affinity_count
        except OSError:
            pass

    # Fallback for counts
    if info.cpu_threads == 0:
        info.cpu_threads = os.cpu_count() or 1
    if info.cpu_cores == 0:
        info.cpu_cores = info.cpu_threads

    # Fallback for model name
    if info.cpu_model == "Unknown":
        try:
            result = run_command("lscpu | grep 'Model name'", timeout=5)
            if result.success and "Model name" in result.output:
                info.cpu_model = result.output.split(":")[-1].strip()
        except Exception:
            pass

    # Fallback for frequency
    if info.cpu_frequency_mhz == 0:
        result = run_command("lscpu | grep 'CPU MHz'", timeout=5)
        if result.success and "CPU MHz" in result.output:
            try:
                info.cpu_frequency_mhz = float(result.output.split(":")[-1].strip())
            except ValueError:
                pass


def _detect_memory(info: SystemInfo) -> None:
    """Detect memory information."""
    try:
        with open("/proc/meminfo") as f:
            meminfo = f.read()

        total_match = re.search(r"MemTotal:\s+(\d+)\s+kB", meminfo)
        if total_match:
            info.ram_mb = int(total_match.group(1)) // 1024

        swap_match = re.search(r"SwapTotal:\s+(\d+)\s+kB", meminfo)
        if swap_match:
            info.swap_mb = int(swap_match.group(1)) // 1024
    except (OSError, ValueError):
        pass


def _detect_os(info: SystemInfo) -> None:
    """Detect OS information."""
    info.os_name = f"{platform.system()} {platform.release()}"
    info.kernel_version = platform.release()
    info.hostname = platform.node()

    # Uptime
    result = run_command("uptime -p", timeout=5)
    if result.success:
        info.uptime = result.output

    # Load average
    try:
        load1, load5, load15 = os.getloadavg()
        info.load_average = f"{load1:.2f} {load5:.2f} {load15:.2f}"
    except (OSError, AttributeError):
        pass


def _detect_disk(info: SystemInfo) -> None:
    """Detect disk information."""
    # Filesystem type for root
    result = run_command("df -T / | tail -1", timeout=5)
    if result.success:
        parts = result.output.split()
        if len(parts) >= 2:
            info.filesystem_type = parts[1]

    # Disk model info
    result = run_command("lsblk -d -o MODEL,SIZE,TYPE 2>/dev/null | head -5", timeout=5)
    if result.success and result.output:
        info.disk_info = result.output.strip()


def _detect_virtualization(info: SystemInfo) -> None:
    """Detect virtualization type."""
    # Check systemd-detect-virt (most reliable)
    result = run_command("systemd-detect-virt 2>/dev/null", timeout=5)
    if result.success and result.output and result.output != "none":
        virt_type = result.output.strip()
        info.virtualization_type = virt_type

        # Try to determine provider
        if "kvm" in virt_type.lower():
            info.virtualization_provider = "KVM"
        elif "vmware" in virt_type.lower():
            info.virtualization_provider = "VMware"
        elif "hyper" in virt_type.lower():
            info.virtualization_provider = "Hyper-V"
        elif "lxc" in virt_type.lower() or "openvz" in virt_type.lower():
            info.virtualization_provider = "Container (LXC/OpenVZ)"
        elif "docker" in virt_type.lower():
            info.virtualization_provider = "Docker"
        else:
            info.virtualization_provider = virt_type
        return

    # Fallback: check various indicators
    checks = [
        ("/sys/class/dmi/id/product_name", "VMware", "VMware"),
        ("/sys/class/dmi/id/product_name", "VirtualBox", "VirtualBox"),
        ("/sys/class/dmi/id/product_name", "QEMU", "KVM/QEMU"),
        ("/proc/vz", None, "OpenVZ"),
        ("/proc/bus/pci/devices", None, "Likely KVM"),
    ]

    for path, match_str, provider in checks:
        try:
            if os.path.exists(path):
                if match_str is None:
                    info.virtualization_type = "virtual"
                    info.virtualization_provider = provider
                    return
                with open(path) as f:
                    content = f.read().strip()
                    if match_str.lower() in content.lower():
                        info.virtualization_type = "virtual"
                        info.virtualization_provider = provider
                        return
        except OSError:
            continue

    # Check dmesg for hints
    result = run_command("dmesg 2>/dev/null | grep -i 'virtual\\|hypervisor\\|kvm\\|vmware' | head -3", timeout=5)
    if result.success and result.output:
        output_lower = result.output.lower()
        if "kvm" in output_lower:
            info.virtualization_type = "kvm"
            info.virtualization_provider = "KVM"
        elif "vmware" in output_lower:
            info.virtualization_type = "vmware"
            info.virtualization_provider = "VMware"
        elif "hyperv" in output_lower:
            info.virtualization_type = "hyperv"
            info.virtualization_provider = "Hyper-V"
        else:
            info.virtualization_type = "virtual"

    if info.virtualization_type == "Unknown":
        info.virtualization_type = "bare metal or unknown"
        info.virtualization_provider = "Unknown"


def _detect_network(info: SystemInfo) -> None:
    """Detect network information."""
    # Interfaces
    result = run_command("ip -o link show | awk -F': ' '{print $2}' | grep -v lo", timeout=5)
    if result.success:
        info.network_interfaces = [
            iface.strip() for iface in result.output.strip().split("\n")
            if iface.strip()
        ]

    # IPv4
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(2)
        s.connect(("8.8.8.8", 80))
        info.ipv4 = s.getsockname()[0]
        s.close()
    except (OSError, socket.timeout):
        pass

    # IPv6
    try:
        s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        s.settimeout(2)
        s.connect(("2001:4860:4860::8888", 80))
        info.ipv6 = s.getsockname()[0]
        s.close()
    except (OSError, socket.timeout):
        pass


def _detect_docker(info: SystemInfo) -> None:
    """Detect Docker version."""
    result = run_command("docker --version 2>/dev/null", timeout=5)
    if result.success:
        info.docker_version = result.output
