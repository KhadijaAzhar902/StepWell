"""Password hashes at full strength."""

from stepwell.accounts.passwords import Passwords


async def test_only_the_right_password_matches() -> None:
    passwords = Passwords()
    stored = await passwords.hash("naïve pässword")
    assert stored.startswith("scrypt$16$8$2$"), "the strength OWASP recommends"
    assert "ssword" not in stored
    assert await passwords.matches("naïve pässword", stored)
    assert not await passwords.matches("naive password", stored)
    assert not await passwords.matches("", None)
