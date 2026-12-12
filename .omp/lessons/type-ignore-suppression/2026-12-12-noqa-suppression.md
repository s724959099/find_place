## 發生什麼
Max 指出 6 處 # noqa 也是壓制，要用正確寫法：子行程改 PyAV、git 移到 verify.sh、誤判改寫法

## 證明
```text
$ sh scripts/verify.sh --pre-commit   # 改之前的 main，加上擋 noqa 後
app/config.py:43:EXAMPLE_PASSWORD_PREFIX = "change-me"  # noqa: S105 - the public placeholder, not a secret
app/media.py:106:        result = subprocess.run(  # noqa: S603 - fixed argv, no shell
app/media.py:107:            ["ffmpeg", "-v", "error", "-y", *args],  # noqa: S607
app/media.py:121:    result = subprocess.run(  # noqa: S603
app/schemas.py:108:    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - OAuth2 token type, not a secret
scripts/check_secrets.py:55:    return subprocess.run(["git", *args], check=True, capture_output=True).stdout  # noqa: S603, S607
verify: suppression comments are not allowed; fix the code instead
exit 1
```

```text
$ sh scripts/verify.sh --pre-commit   # 變體：另一個檔、大寫 NOQA（ruff 不分大小寫都認）
tests/_probe_variant.py:1:import os  # NOQA
verify: suppression comments are not allowed; fix the code instead
variant exit 1
```

```text
$ sh scripts/verify.sh --pre-commit   # 審查補的變體：整檔壓制
tests/_probe_variant.py:1:# ruff: noqa: S603
verify: suppression comments are not allowed; fix the code instead
[# ruff: noqa: S603] exit 1
tests/_probe_variant.py:1:# pyright: basic
verify: suppression comments are not allowed; fix the code instead
[# pyright: basic] exit 1
```
