"""Turn microphone facts into one likely cause. Reads settings only, never records."""
import winreg

ACTIVE = 1
CONSENT = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"


def privacy():
    """True if allowed, False if Windows blocks desktop apps from the microphone, None if unknown."""
    seen = []
    for hive, key in ((winreg.HKEY_LOCAL_MACHINE, CONSENT), (winreg.HKEY_CURRENT_USER, CONSENT),
                      (winreg.HKEY_CURRENT_USER, CONSENT + r"\NonPackaged")):
        try:
            with winreg.OpenKey(hive, key) as handle:
                seen.append(winreg.QueryValueEx(handle, "Value")[0])
        except OSError:
            continue
    return False if "Deny" in seen else True if "Allow" in seen else None


def conclude(devices, allowed):
    """(finding, suggested next goal, default microphone name). A finding is a likely cause, not proof."""
    active = [d for d in devices if d["state"] == ACTIVE]
    default = next((d for d in active if d["preferred"]), None)
    name = default["name"] if default else ""
    if not active:
        return "mic_none", "sound_settings", name
    if allowed is False:
        return "mic_blocked", "mic_settings", name
    if not default:
        return "mic_no_default", "sound_settings", name
    if default["muted"]:
        return "mic_muted", "unmute", name
    if default["level"] == 0:
        return "mic_level_zero", "sound_settings", name
    return ("mic_several" if len(active) > 1 else "mic_ok"), "sound_settings", name
