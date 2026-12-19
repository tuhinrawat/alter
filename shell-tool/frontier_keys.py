"""frontier_keys.py - API keys for the frontier providers, kept in Windows Credential Manager (never in a file).

Each key is a generic credential named "Strata/frontier/<provider>", visible in Control Panel > Credential Manager >
Windows Credentials. The page can set or delete a key; it can only ever read back whether one is set and its last 4
characters.
"""
import ctypes
from ctypes import wintypes

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
PREFIX = "Strata/frontier/"


class CREDENTIAL(ctypes.Structure):
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_char)), ("Persist", wintypes.DWORD),
                ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                ("UserName", wintypes.LPWSTR)]


_adv = ctypes.WinDLL("advapi32", use_last_error=True)
_adv.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
_adv.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
_adv.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_adv.CredFree.argtypes = [ctypes.c_void_p]


def set_key(provider, secret):
    blob = secret.encode("utf-16-le")
    c = CREDENTIAL()
    c.Type = CRED_TYPE_GENERIC
    c.TargetName = PREFIX + provider
    c.Comment = "Strata frontier API key"
    c.CredentialBlobSize = len(blob)
    c.CredentialBlob = ctypes.cast(ctypes.create_string_buffer(blob, len(blob)), ctypes.POINTER(ctypes.c_char))
    c.Persist = CRED_PERSIST_LOCAL_MACHINE
    c.UserName = "strata"
    if not _adv.CredWriteW(ctypes.byref(c), 0):
        raise OSError(ctypes.get_last_error(), "could not save the key in Credential Manager")


def get_key(provider):
    p = ctypes.POINTER(CREDENTIAL)()
    if not _adv.CredReadW(PREFIX + provider, CRED_TYPE_GENERIC, 0, ctypes.byref(p)):
        return None
    try:
        n = p.contents.CredentialBlobSize
        return ctypes.string_at(p.contents.CredentialBlob, n).decode("utf-16-le")
    finally:
        _adv.CredFree(p)


def delete_key(provider):
    return bool(_adv.CredDeleteW(PREFIX + provider, CRED_TYPE_GENERIC, 0))


def describe(provider):
    k = get_key(provider)
    return {"set": bool(k), "last4": k[-4:] if k and len(k) > 8 else ""}


# ---- any Strata secret (integrations): the same Credential Manager store under a full target name
def set_cred(target, secret, comment="Strata secret"):
    blob = secret.encode("utf-16-le")
    c = CREDENTIAL()
    c.Type = CRED_TYPE_GENERIC
    c.TargetName = target
    c.Comment = comment
    c.CredentialBlobSize = len(blob)
    c.CredentialBlob = ctypes.cast(ctypes.create_string_buffer(blob, len(blob)), ctypes.POINTER(ctypes.c_char))
    c.Persist = CRED_PERSIST_LOCAL_MACHINE
    c.UserName = "strata"
    if not _adv.CredWriteW(ctypes.byref(c), 0):
        raise OSError(ctypes.get_last_error(), "could not save the secret in Credential Manager")


def get_cred(target):
    p = ctypes.POINTER(CREDENTIAL)()
    if not _adv.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(p)):
        return None
    try:
        return ctypes.string_at(p.contents.CredentialBlob, p.contents.CredentialBlobSize).decode("utf-16-le")
    finally:
        _adv.CredFree(p)


def delete_cred(target):
    return bool(_adv.CredDeleteW(target, CRED_TYPE_GENERIC, 0))
