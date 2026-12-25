"""假 iPhone：python packaging/fake_phone.py 端口。照苹果的规矩应答：没授权就要先点“信任”，加密连接时会核对电脑的证书。
控制：往同一端口发一行 plug 序号 / unplug / trust / deny。数据全是编的。"""
import os, plistlib, socketserver, ssl, struct, sys, tempfile, uuid
from cryptography import x509
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric import rsa

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUB = KEY.public_key().public_bytes(ser.Encoding.PEM, ser.PublicFormat.PKCS1)
PHONES = [("iPhone14,3", "3", "LL/A", 256e9), ("iPhone17,1", "1", "CH/A", 512e9), ("iPhone15,4", "9", "J/A", 128e9)]
now = {"on": None, "tap": "", "paired": {}, "id": 0}


def read(s, n):
    b = b""
    while len(b) < n:
        c = s.recv(n - len(b))
        if not c:
            raise EOFError
        b += c
    return b


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            self.serve()
        except (EOFError, OSError) as e:
            if isinstance(e, ssl.SSLError):
                print("证书没通过", e, flush=True)

    def serve(self):
        s = self.request
        head = read(s, 4)
        if head in (b"plug", b"unpl", b"trus", b"deny"):
            word = (head + s.recv(50)).decode().split()
            if word[0] == "plug":
                now.update(on=int(word[1]), tap="", id=now["id"] + 1)
            elif word[0] == "unplug":
                now.update(on=None)
            else:
                now.update(tap=word[0])
            return s.sendall(b"ok")
        while True:
            size, _, _, tag = struct.unpack("<4I", head + read(s, 12))
            m = plistlib.loads(read(s, size - 16))
            kind, out = m["MessageType"], {"MessageType": "Result", "Number": 0}
            if kind == "ListDevices":
                out = {"DeviceList": [] if now["on"] is None else [{"DeviceID": now["id"], "Properties": {"SerialNumber": f"FAKE-UDID-{now['on']}", "ConnectionType": "USB"}}]}
            elif kind == "ReadBUID":
                out = {"BUID": "FAKE-BUID"}
            elif kind == "ReadPairRecord":
                out["Number"] = 2
            p = plistlib.dumps(out)
            s.sendall(struct.pack("<4I", 16 + len(p), 1, 8, tag) + p)
            if kind == "Connect":
                return self.phone(s)
            head = read(s, 4)

    def phone(self, s):
        n, secure = now["on"], False
        product, color, region, disk = PHONES[n]
        plain = {"DevicePublicKey": PUB, "WiFiAddress": "00:00:00:00:00:00"}
        full = {"DeviceClass": "iPhone", "ProductType": product, "SerialNumber": f"FAKESERIAL{n}", "RegionInfo": region, "DeviceColor": "1",
                "InternationalMobileEquipmentIdentity": f"00000000000000{n}", "InternationalMobileEquipmentIdentity2": f"00000000000001{n}"}
        while True:
            m = plistlib.loads(read(s, struct.unpack(">I", read(s, 4))[0]))
            assert not secure or m["Request"] != "Pair"
            out = {"Request": m["Request"]}
            if m["Request"] == "GetValue":
                if m.get("Key"):
                    v = {**plain, **({"TotalDiskCapacity": int(disk), "DeviceEnclosureColor": color, "RegulatoryModelNumber": "A0000"} if secure else {})}.get(m["Key"])
                else:
                    v = full if secure else {"DeviceClass": "iPhone"}
                out.update({"Value": v} if v is not None else {"Error": "MissingValue"})
            elif m["Request"] == "Pair":
                assert not [k for k in m["PairRecord"] if "PrivateKey" in k], "私钥不能发给手机"
                if now["tap"] == "trust":
                    now["paired"][n] = m["PairRecord"]
                    out["EscrowBag"] = b"bag"
                else:
                    out["Error"] = "UserDeniedPairing" if now["tap"] == "deny" else "PairingDialogResponsePending"
            elif m["Request"] == "StartSession":
                rec = now["paired"].get(n)
                if not rec or rec["HostID"] != m["HostID"]:
                    out["Error"] = "InvalidHostID"
            p = plistlib.dumps(out)
            s.sendall(struct.pack(">I", len(p)) + p)
            if m["Request"] == "StartSession" and "Error" not in out:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.verify_mode = ssl.CERT_REQUIRED  # 电脑必须拿得出当初配对的那张证书
                ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN  # 苹果的配对证书没有名字，手机认的就是这一张
                ctx.load_verify_locations(cadata=rec["HostCertificate"].decode())
                root = x509.load_pem_x509_certificate(rec["RootCertificate"])
                for k in ("HostCertificate", "DeviceCertificate"):
                    x509.load_pem_x509_certificate(rec[k]).verify_directly_issued_by(root)
                with tempfile.TemporaryDirectory() as d:
                    pem = os.path.join(d, "p")
                    with open(pem, "wb") as f:
                        f.write(rec["DeviceCertificate"] + KEY.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
                    ctx.load_cert_chain(pem)
                s, secure = ctx.wrap_socket(s, server_side=True), True


class S(socketserver.ThreadingTCPServer):
    daemon_threads = allow_reuse_address = True


if __name__ == "__main__":
    S(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
