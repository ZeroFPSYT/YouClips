"""Python confía en los certificados de Windows.

Los antivirus que revisan el HTTPS (Kaspersky, 11/11) ponen su propio
certificado en Windows; Python no lo ve y corta con
CERTIFICATE_VERIFY_FAILED. `truststore` le hace usar los de Windows.
Si no está instalado, sigue todo como antes.
"""

_listo = False


def usar_certificados_de_windows():
    global _listo
    if _listo:
        return True
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:
        return False
    _listo = True
    return True
