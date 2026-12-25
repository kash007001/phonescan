"""Windows 上只装苹果驱动、没装 iTunes 时，没人会让手机弹“信任”，由这里发起。流程和苹果软件一样：生成一套只存在本机的证书，手机点“信任”后收下。"""
import os, plistlib, uuid
from datetime import datetime, timedelta, timezone
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

PEM = serialization.Encoding.PEM


def certificates(device_key):
    """device_key 是手机给的公钥。返回配对要用的证书和私钥。"""
    now, none = datetime.now(timezone.utc), x509.Name([])
    root, host = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))

    def cert(key, ca):
        b = (x509.CertificateBuilder().subject_name(none).issuer_name(none).public_key(key).serial_number(1 if ca else x509.random_serial_number())
             .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=3650))
             .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
             .add_extension(x509.SubjectKeyIdentifier.from_public_key(key), critical=False))
        if not ca:
            b = b.add_extension(x509.KeyUsage(True, False, True, False, False, False, False, False, False), critical=True)
        return b.sign(root, hashes.SHA256()).public_bytes(PEM)

    private = lambda k: k.private_bytes(PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption())
    return {"DeviceCertificate": cert(serialization.load_pem_public_key(device_key), False), "HostCertificate": cert(host.public_key(), False),
            "RootCertificate": cert(root.public_key(), True), "HostPrivateKey": private(host), "RootPrivateKey": private(root)}


waiting = {}  # 弹窗出来后要拿同一套证书反复问，直到用户点了


def pair(ask, udid, buid):
    """请手机弹“信任”。返回 (结果, 记录)：ok / wait（等用户点）/ denied（点了不信任）。"""
    if udid not in waiting:
        key = ask(Request="GetValue", Key="DevicePublicKey").get("Value")
        if not key:
            return "wait", None
        waiting[udid] = {**certificates(key), "HostID": str(uuid.uuid4()).upper(), "SystemBUID": buid}
    rec = waiting[udid]
    r = ask(Request="Pair", ProtocolVersion="2", PairRecord={k: v for k, v in rec.items() if "PrivateKey" not in k}, PairingOptions={"ExtendedPairingErrors": True})
    if r.get("Error") == "UserDeniedPairing":
        del waiting[udid]
        return "denied", None
    if "Error" in r:  # PairingDialogResponsePending：等用户点；PasswordProtected：等解锁
        return "wait", None
    if r.get("EscrowBag"):
        rec["EscrowBag"] = r["EscrowBag"]
    if wifi := ask(Request="GetValue", Key="WiFiAddress").get("Value"):
        rec["WiFiMACAddress"] = wifi
    return "ok", waiting.pop(udid)


def save(folder, udid, rec):
    os.makedirs(folder, mode=0o700, exist_ok=True)
    with open(os.path.join(folder, udid + ".plist"), "wb") as f:
        plistlib.dump(rec, f)
