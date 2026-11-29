"""Pure-Python 3.12 stdlib secp256k1 ECDSA (RFC 6979 + EIP-2) & Hyperliquid EIP-712 PhantomAgent signer."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from pathlib import Path
from typing import Any, Literal, Mapping, Optional

from src.hyperliquid_rv.exchange.client import (
    LiveTradingDisabledError,
    SigningUnavailableError,
    _validate_eth_address_bytes,
    build_phantom_agent_digest,
    keccak_256,
    resolve_testnet_env,
)

# Optional cross-check / acceleration capability probe (never required at runtime)
try:
    import eth_account as _eth_account_mod  # type: ignore[import-not-found]
    from eth_account.messages import encode_typed_data as _encode_typed_data_fn  # type: ignore[import-not-found]

    _acct_cls = getattr(_eth_account_mod, "Account", None)
    ETH_ACCOUNT_AVAILABLE: bool = bool(
        getattr(_eth_account_mod, "__file__", None)
        and _acct_cls is not None
        and hasattr(_acct_cls, "sign_typed_data")
        and callable(_encode_typed_data_fn)
    )
except ImportError:
    _eth_account_mod = None  # type: ignore[assignment]
    _encode_typed_data_fn = None  # type: ignore[assignment]
    ETH_ACCOUNT_AVAILABLE = False

# secp256k1 domain parameters (SEC 2 v2)
_SECP256K1_P: int = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_SECP256K1_N: int = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_SECP256K1_HALF_N: int = _SECP256K1_N // 2
_SECP256K1_GX: int = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
_SECP256K1_GY: int = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
_SECP256K1_G: tuple[int, int] = (_SECP256K1_GX, _SECP256K1_GY)

# EIP-712 constants for Hyperliquid L1 PhantomAgent
_EIP712_DOMAIN_TYPEHASH: bytes = keccak_256(
    b"EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"
)
_PHANTOM_DOMAIN_SEPARATOR: bytes = keccak_256(
    _EIP712_DOMAIN_TYPEHASH
    + keccak_256(b"Exchange")
    + keccak_256(b"1")
    + (1337).to_bytes(32, "big")
    + bytes(32)
)
_AGENT_TYPEHASH: bytes = keccak_256(b"Agent(string source,bytes32 connectionId)")
_SOURCE_A_HASH: bytes = keccak_256(b"a")
_SOURCE_B_HASH: bytes = keccak_256(b"b")

_HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_JPoint = tuple[int, int, int]
_REPO_ROOT: Path = Path(__file__).resolve().parents[3]


# ---------------------------------------------------------------------------
# Jacobian secp256k1 point arithmetic
# ---------------------------------------------------------------------------

def _is_on_curve(x: int, y: int) -> bool:
    if not (0 <= x < _SECP256K1_P and 0 <= y < _SECP256K1_P):
        return False
    return ((y * y) - (x * x * x + 7)) % _SECP256K1_P == 0


def _j_is_inf(pt: _JPoint) -> bool:
    return pt[2] == 0


def _j_double(pt: _JPoint) -> _JPoint:
    x1, y1, z1 = pt
    if z1 == 0 or y1 == 0:
        return (0, 1, 0)
    xx = (x1 * x1) % _SECP256K1_P
    yy = (y1 * y1) % _SECP256K1_P
    yyyy = (yy * yy) % _SECP256K1_P
    s = (4 * x1 * yy) % _SECP256K1_P
    m = (3 * xx) % _SECP256K1_P
    x3 = (m * m - 2 * s) % _SECP256K1_P
    y3 = (m * (s - x3) - 8 * yyyy) % _SECP256K1_P
    z3 = (2 * y1 * z1) % _SECP256K1_P
    return (x3, y3, z3)


def _j_add(p: _JPoint, q: _JPoint) -> _JPoint:
    if p[2] == 0:
        return q
    if q[2] == 0:
        return p
    x1, y1, z1 = p
    x2, y2, z2 = q
    z1z1 = (z1 * z1) % _SECP256K1_P
    z2z2 = (z2 * z2) % _SECP256K1_P
    u1 = (x1 * z2z2) % _SECP256K1_P
    u2 = (x2 * z1z1) % _SECP256K1_P
    s1 = (y1 * z2 * z2z2) % _SECP256K1_P
    s2 = (y2 * z1 * z1z1) % _SECP256K1_P
    if u1 == u2:
        if s1 != s2:
            return (0, 1, 0)
        return _j_double(p)
    h = (u2 - u1) % _SECP256K1_P
    r = (s2 - s1) % _SECP256K1_P
    hh = (h * h) % _SECP256K1_P
    hhh = (h * hh) % _SECP256K1_P
    v = (u1 * hh) % _SECP256K1_P
    x3 = (r * r - hhh - 2 * v) % _SECP256K1_P
    y3 = (r * (v - x3) - s1 * hhh) % _SECP256K1_P
    z3 = (h * z1 * z2) % _SECP256K1_P
    return (x3, y3, z3)


def _to_affine(pt: _JPoint) -> tuple[int, int]:
    x, y, z = pt
    if z == 0:
        raise ValueError("Cannot convert point at infinity to affine coordinates")
    z_inv = pow(z, -1, _SECP256K1_P)
    z_inv2 = (z_inv * z_inv) % _SECP256K1_P
    z_inv3 = (z_inv2 * z_inv) % _SECP256K1_P
    return ((x * z_inv2) % _SECP256K1_P, (y * z_inv3) % _SECP256K1_P)


def _scalar_mul_jac(k: int, pt: tuple[int, int]) -> _JPoint:
    k_mod = k % _SECP256K1_N
    if k_mod == 0:
        return (0, 1, 0)
    r0: _JPoint = (0, 1, 0)
    r1: _JPoint = (pt[0] % _SECP256K1_P, pt[1] % _SECP256K1_P, 1)
    for bit in range(255, -1, -1):
        if (k_mod >> bit) & 1:
            r0 = _j_add(r0, r1)
            r1 = _j_double(r1)
        else:
            r1 = _j_add(r0, r1)
            r0 = _j_double(r0)
    return r0


def _scalar_mul_affine(k: int, pt: tuple[int, int]) -> tuple[int, int]:
    res = _scalar_mul_jac(k, pt)
    if _j_is_inf(res):
        raise ValueError("Scalar multiplication resulted in point at infinity")
    ax, ay = _to_affine(res)
    if not _is_on_curve(ax, ay):
        raise RuntimeError("Derived secp256k1 point failed curve equation invariant")
    return ax, ay


# ---------------------------------------------------------------------------
# Secret-free key/address validation & EIP-55 address helpers
# ---------------------------------------------------------------------------

def validate_private_key_format(private_key: str) -> str:
    """Validate a secp256k1 32-byte private key hex string without leaking key material."""
    if not isinstance(private_key, str):
        raise ValueError(
            "Invalid HL_TESTNET_SECRET_KEY format: expected 64 hex characters (optional 0x prefix) within secp256k1 range"
        )
    cleaned = private_key.strip()
    if cleaned.startswith(("0x", "0X")):
        cleaned = cleaned[2:]
    if not _HEX64_RE.fullmatch(cleaned):
        raise ValueError(
            "Invalid HL_TESTNET_SECRET_KEY format: expected 64 hex characters (optional 0x prefix) within secp256k1 range"
        )
    scalar = int(cleaned, 16)
    if not (1 <= scalar < _SECP256K1_N):
        raise ValueError(
            "Invalid HL_TESTNET_SECRET_KEY format: expected 64 hex characters (optional 0x prefix) within secp256k1 range"
        )
    return "0x" + cleaned.lower()


def to_checksum_address(addr_bytes: bytes) -> str:
    """Convert 20-byte Ethereum address to EIP-55 mixed-case checksum string."""
    if not isinstance(addr_bytes, (bytes, bytearray)) or len(addr_bytes) != 20:
        raise ValueError(f"Expected 20-byte address, got {len(addr_bytes) if isinstance(addr_bytes, (bytes, bytearray)) else type(addr_bytes)!r}")
    hex_addr = bytes(addr_bytes).hex()
    digest_hex = keccak_256(hex_addr.encode("ascii")).hex()
    chars = [
        ch.upper() if (ch.isalpha() and int(digest_hex[idx], 16) >= 8) else ch
        for idx, ch in enumerate(hex_addr)
    ]
    return "0x" + "".join(chars)


def validate_eth_address(address: str, label: str = "address") -> str:
    """Validate 20-byte 0x-prefixed hex address and return EIP-55 checksummed representation."""
    raw = _validate_eth_address_bytes(address, label=label)
    return to_checksum_address(raw)


def pubkey_to_eth_address_bytes(qx: int, qy: int) -> bytes:
    """Derive 20-byte Ethereum address from uncompressed affine secp256k1 public key."""
    if not _is_on_curve(qx, qy):
        raise ValueError("Public key point is not on secp256k1 curve")
    uncompressed = qx.to_bytes(32, "big") + qy.to_bytes(32, "big")
    return keccak_256(uncompressed)[12:]


# ---------------------------------------------------------------------------
# RFC 6979 deterministic ECDSA signing + EIP-2 low-s + ecrecover
# ---------------------------------------------------------------------------

def sign_digest_rfc6979(priv_int: int, digest32: bytes) -> tuple[int, int, int]:
    """Sign a 32-byte digest deterministically via RFC 6979 (HMAC-SHA256) and EIP-2 low-s.

    Returns (r, s, v) with 1 <= r < N, 1 <= s <= N // 2, and v in (27, 28).
    """
    if not (1 <= priv_int < _SECP256K1_N):
        raise ValueError("Scalar private key out of valid secp256k1 range")
    if not isinstance(digest32, (bytes, bytearray)) or len(digest32) != 32:
        raise ValueError("digest32 must be exactly 32 bytes")

    z = int.from_bytes(digest32, "big")
    z_mod = z % _SECP256K1_N
    x_bytes = priv_int.to_bytes(32, "big")
    h1_bytes = z_mod.to_bytes(32, "big")

    v_hmac = b"\x01" * 32
    k_hmac = b"\x00" * 32

    k_hmac = hmac.new(k_hmac, v_hmac + b"\x00" + x_bytes + h1_bytes, hashlib.sha256).digest()
    v_hmac = hmac.new(k_hmac, v_hmac, hashlib.sha256).digest()
    k_hmac = hmac.new(k_hmac, v_hmac + b"\x01" + x_bytes + h1_bytes, hashlib.sha256).digest()
    v_hmac = hmac.new(k_hmac, v_hmac, hashlib.sha256).digest()

    while True:
        t_bytes = b""
        while len(t_bytes) < 32:
            v_hmac = hmac.new(k_hmac, v_hmac, hashlib.sha256).digest()
            t_bytes += v_hmac
        k_cand = int.from_bytes(t_bytes[:32], "big")
        if 1 <= k_cand < _SECP256K1_N:
            rx, ry = _scalar_mul_affine(k_cand, _SECP256K1_G)
            if 1 <= rx < _SECP256K1_N:
                r_val = rx
                s_val = (pow(k_cand, -1, _SECP256K1_N) * (z + r_val * priv_int)) % _SECP256K1_N
                if s_val != 0:
                    recid = ry & 1
                    if s_val > _SECP256K1_HALF_N:
                        s_val = _SECP256K1_N - s_val
                        recid ^= 1
                    return r_val, s_val, 27 + recid
        k_hmac = hmac.new(k_hmac, v_hmac + b"\x00", hashlib.sha256).digest()
        v_hmac = hmac.new(k_hmac, v_hmac, hashlib.sha256).digest()


def ecrecover_eth_address(
    digest32: bytes,
    r: int,
    s: int,
    v: int,
    *,
    enforce_low_s: bool = True,
) -> str:
    """Recover EIP-55 Ethereum address from 32-byte digest and ECDSA signature (r, s, v)."""
    if not isinstance(digest32, (bytes, bytearray)) or len(digest32) != 32:
        raise ValueError("digest32 must be exactly 32 bytes")
    if v not in (27, 28):
        raise ValueError(f"v must be 27 or 28, got {v!r}")
    if not (1 <= r < _SECP256K1_N):
        raise ValueError("r out of valid [1, N-1] range")
    max_s = _SECP256K1_HALF_N if enforce_low_s else (_SECP256K1_N - 1)
    if not (1 <= s <= max_s):
        raise ValueError("s out of valid EIP-2 low-s range" if enforce_low_s else "s out of valid [1, N-1] range")

    x = r
    y2 = (pow(x, 3, _SECP256K1_P) + 7) % _SECP256K1_P
    y = pow(y2, (_SECP256K1_P + 1) // 4, _SECP256K1_P)
    if (y * y) % _SECP256K1_P != y2:
        raise ValueError("Invalid ECDSA signature: r is not a valid x-coordinate on secp256k1")

    recid = v - 27
    if (y & 1) != recid:
        y = _SECP256K1_P - y

    r_point = (x, y)
    z = int.from_bytes(digest32, "big")
    r_inv = pow(r, -1, _SECP256K1_N)
    u1 = (-z * r_inv) % _SECP256K1_N
    u2 = (s * r_inv) % _SECP256K1_N

    q_jac = _j_add(_scalar_mul_jac(u1, _SECP256K1_G), _scalar_mul_jac(u2, r_point))
    if _j_is_inf(q_jac):
        raise ValueError("ECDSA key recovery produced point at infinity")
    qx, qy = _to_affine(q_jac)
    return to_checksum_address(pubkey_to_eth_address_bytes(qx, qy))


# ---------------------------------------------------------------------------
# Hyperliquid L1 PhantomAgent EIP-712 hashing
# ---------------------------------------------------------------------------

def hash_phantom_agent_eip712(
    action: Mapping[str, Any],
    nonce_ms: int,
    *,
    is_mainnet: bool = False,
    vault_address: Optional[str] = None,
    expires_after_ms: Optional[int] = None,
) -> tuple[bytes, bytes, dict[str, Any]]:
    """Compute Hyperliquid EIP-712 PhantomAgent signing digest, connectionId, and typed_data."""
    connection_id, typed_data = build_phantom_agent_digest(
        action,
        nonce_ms,
        is_mainnet=is_mainnet,
        vault_address=vault_address,
        expires_after_ms=expires_after_ms,
    )
    source_hash = _SOURCE_A_HASH if is_mainnet else _SOURCE_B_HASH
    struct_hash = keccak_256(_AGENT_TYPEHASH + source_hash + connection_id)
    eip712_digest = keccak_256(b"\x19\x01" + _PHANTOM_DOMAIN_SEPARATOR + struct_hash)
    return eip712_digest, connection_id, typed_data


# ---------------------------------------------------------------------------
# Signer implementations
# ---------------------------------------------------------------------------

def _read_dotenv_keys(dotenv_path: Path, keys: tuple[str, ...]) -> dict[str, str]:
    found: dict[str, str] = {}
    if not dotenv_path.is_file():
        return found
    wanted = set(keys)
    try:
        for raw_line in dotenv_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k_clean = k.strip()
            if k_clean in wanted:
                v_clean = v.strip()
                if len(v_clean) >= 2 and v_clean[0] == v_clean[-1] and v_clean[0] in ('"', "'"):
                    v_clean = v_clean[1:-1].strip()
                if v_clean:
                    found[k_clean] = v_clean
    except OSError:
        return {}
    return found


class Secp256k1Signer:
    """Pure-Python 3.12 stdlib secp256k1 SignerProtocol implementation for Hyperliquid L1."""

    def __init__(
        self,
        private_key: str,
        *,
        allow_mainnet: bool = False,
        verify_after_sign: bool = True,
        backend: Literal["pure_python", "auto", "eth_account"] = "pure_python",
    ) -> None:
        if backend not in ("pure_python", "auto", "eth_account"):
            raise ValueError(f"Unsupported signer backend: {backend!r}")
        if backend == "eth_account" and not ETH_ACCOUNT_AVAILABLE:
            raise SigningUnavailableError(
                "Requested backend='eth_account' but eth_account is not installed"
            )
        norm_hex = validate_private_key_format(private_key)
        self._priv_int: int = int(norm_hex[2:], 16)
        self._allow_mainnet: bool = bool(allow_mainnet)
        self._verify_after_sign: bool = bool(verify_after_sign)
        self._backend: str = (
            "eth_account"
            if (backend == "eth_account" or (backend == "auto" and ETH_ACCOUNT_AVAILABLE))
            else "pure_python"
        )
        self._qx, self._qy = _scalar_mul_affine(self._priv_int, _SECP256K1_G)
        self._address_bytes: bytes = pubkey_to_eth_address_bytes(self._qx, self._qy)
        self._address: str = to_checksum_address(self._address_bytes)

    @property
    def address(self) -> str:
        return self._address

    @property
    def address_lower(self) -> str:
        return self._address.lower()

    @property
    def allow_mainnet(self) -> bool:
        return self._allow_mainnet

    @property
    def backend(self) -> str:
        return self._backend

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(address={self._address!r}, "
            f"allow_mainnet={self._allow_mainnet!r}, backend={self._backend!r})"
        )

    def __str__(self) -> str:
        return self.__repr__()

    def sign_digest(self, digest32: bytes) -> dict[str, Any]:
        if not isinstance(digest32, (bytes, bytearray)) or len(digest32) != 32:
            raise ValueError("digest32 must be exactly 32 bytes")
        digest_bytes = bytes(digest32)
        if self._backend == "eth_account" and ETH_ACCOUNT_AVAILABLE and _eth_account_mod is not None:
            acct = _eth_account_mod.Account.from_key(self._priv_int.to_bytes(32, "big"))
            signed = acct.unsafe_sign_hash(digest_bytes)
            r_val, s_val, v_val = int(signed.r), int(signed.s), int(signed.v)
        else:
            r_val, s_val, v_val = sign_digest_rfc6979(self._priv_int, digest_bytes)

        if self._verify_after_sign:
            recovered = ecrecover_eth_address(digest_bytes, r_val, s_val, v_val)
            if recovered != self._address:
                raise RuntimeError("ECDSA signature self-verification failed address match")

        return {
            "r": f"0x{r_val:064x}",
            "s": f"0x{s_val:064x}",
            "v": int(v_val),
        }

    def sign_l1_action(
        self,
        action: Mapping[str, Any],
        nonce_ms: int,
        *,
        is_mainnet: bool = False,
        vault_address: Optional[str] = None,
        expires_after_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        if is_mainnet and not self._allow_mainnet:
            raise LiveTradingDisabledError(
                "Mainnet L1 signing is strictly disabled on this signer"
            )
        eip712_digest, _, _ = hash_phantom_agent_eip712(
            action,
            nonce_ms,
            is_mainnet=is_mainnet,
            vault_address=vault_address,
            expires_after_ms=expires_after_ms,
        )
        return self.sign_digest(eip712_digest)


class HyperliquidEnvSigner(Secp256k1Signer):
    """Testnet-gated Secp256k1Signer supporting Master EOA and API/Agent wallet modes."""

    def __init__(
        self,
        private_key: str,
        *,
        master_account_address: Optional[str] = None,
        allow_mainnet: bool = False,
        verify_after_sign: bool = True,
        backend: Literal["pure_python", "auto", "eth_account"] = "pure_python",
    ) -> None:
        if allow_mainnet:
            raise LiveTradingDisabledError(
                "HyperliquidEnvSigner forbids allow_mainnet=True while live trading is disabled"
            )
        super().__init__(
            private_key,
            allow_mainnet=False,
            verify_after_sign=verify_after_sign,
            backend=backend,
        )
        if master_account_address is not None and str(master_account_address).strip():
            self.master_account_address: str = validate_eth_address(
                str(master_account_address).strip(),
                label="HL_TESTNET_ACCOUNT_ADDRESS",
            )
        else:
            self.master_account_address = self.address
        self.is_agent_wallet: bool = self.master_account_address.lower() != self.address_lower
        self.wallet_mode: Literal["api_wallet", "master_wallet"] = (
            "api_wallet" if self.is_agent_wallet else "master_wallet"
        )

    def __repr__(self) -> str:
        return (
            f"HyperliquidEnvSigner(address={self._address!r}, "
            f"master_account_address={self.master_account_address!r}, "
            f"wallet_mode={self.wallet_mode!r}, backend={self._backend!r})"
        )

    @classmethod
    def from_env(
        cls,
        *,
        network: Literal["testnet", "mainnet"] = "testnet",
        env: Optional[Mapping[str, str]] = None,
        dotenv_path: Optional[Path | str] = None,
        account_address_override: Optional[str] = None,
    ) -> "HyperliquidEnvSigner":
        if network != "testnet":
            raise LiveTradingDisabledError(
                f"HyperliquidEnvSigner supports testnet only; forbidden network={network!r}"
            )
        active_env = os.environ if env is None else env
        if str(active_env.get("PAA_SIGNING_DISABLED", "")).strip() == "1":
            raise SigningUnavailableError("Signing disabled via PAA_SIGNING_DISABLED=1")

        env_account, env_secret = resolve_testnet_env(active_env)
        eff_account = str(account_address_override or "").strip() or env_account
        eff_secret = env_secret

        eff_dotenv: Optional[Path] = None
        if dotenv_path is not None:
            eff_dotenv = Path(dotenv_path)
        elif env is None:
            eff_dotenv = _REPO_ROOT / ".env"

        if eff_dotenv is not None and (not eff_account or not eff_secret):
            dotenv_vals = _read_dotenv_keys(
                eff_dotenv,
                ("HL_TESTNET_ACCOUNT_ADDRESS", "HL_TESTNET_SECRET_KEY"),
            )
            if not eff_account:
                eff_account = dotenv_vals.get("HL_TESTNET_ACCOUNT_ADDRESS", "")
            if not eff_secret:
                eff_secret = dotenv_vals.get("HL_TESTNET_SECRET_KEY", "")

        if not eff_secret:
            raise SigningUnavailableError("HL_TESTNET_SECRET_KEY is not provisioned")

        return cls(
            eff_secret,
            master_account_address=eff_account or None,
            allow_mainnet=False,
        )


__all__ = [
    "ETH_ACCOUNT_AVAILABLE",
    "HyperliquidEnvSigner",
    "Secp256k1Signer",
    "ecrecover_eth_address",
    "hash_phantom_agent_eip712",
    "pubkey_to_eth_address_bytes",
    "sign_digest_rfc6979",
    "to_checksum_address",
    "validate_eth_address",
    "validate_private_key_format",
]
