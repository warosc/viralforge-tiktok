"""Hashing de contraseñas con bcrypt.

Se usa `bcrypt` directo y no passlib: passlib 1.7.4 rompe con bcrypt >= 4.1
(lee `bcrypt.__about__`, que ya no existe) y arrastra un warning que no se puede
silenciar limpiamente. La API que necesitamos son dos funciones; la capa de
abstracción no compensa.
"""

from __future__ import annotations

import bcrypt

from viralforge.application.common.ports import PasswordHasherPort

# bcrypt trunca silenciosamente a 72 bytes. Si no lo controlamos, dos
# contraseñas largas que compartan los primeros 72 bytes son la misma.
_BCRYPT_MAX_BYTES = 72


class BcryptPasswordHasher(PasswordHasherPort):
    def __init__(self, *, rounds: int = 12) -> None:
        self._rounds = rounds

    def hash(self, plain: str) -> str:
        return bcrypt.hashpw(self._prepare(plain), bcrypt.gensalt(rounds=self._rounds)).decode()

    def verify(self, plain: str, hashed: str) -> bool:
        try:
            return bcrypt.checkpw(self._prepare(plain), hashed.encode())
        except (ValueError, TypeError):
            # Hash corrupto en la base de datos. Es un fallo de verificación, no
            # una excepción: un registro roto no puede tumbar el login de todos.
            return False

    def needs_rehash(self, hashed: str) -> bool:
        """True si el hash se generó con menos rounds de los que exigimos hoy.

        Formato: $2b$<rounds>$<salt+hash>
        """
        try:
            cost = int(hashed.split("$")[2])
        except (IndexError, ValueError):
            return True  # ilegible: rehashear en el próximo login
        return cost < self._rounds

    @staticmethod
    def _prepare(plain: str) -> bytes:
        return plain.encode("utf-8")[:_BCRYPT_MAX_BYTES]
