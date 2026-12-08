import aiohttp


class BedolagaError(Exception):
    pass


class BedolagaClient:
    def __init__(self, base_url: str, api_key: str):
        self.base_url = base_url.rstrip("/")
        self._headers = {"X-API-Key": api_key}
        self._timeout = aiohttp.ClientTimeout(total=30)

    async def health(self) -> dict:
        url = f"{self.base_url}/health"
        async with aiohttp.ClientSession(timeout=self._timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    raise BedolagaError(f"GET {url}: HTTP {resp.status}")
                return await resp.json()

    async def get_user_id(self, telegram_id: int) -> int | None:
        url = f"{self.base_url}/users/by-telegram-id/{telegram_id}"
        async with aiohttp.ClientSession(
            headers=self._headers, timeout=self._timeout
        ) as session:
            async with session.get(url) as resp:
                if resp.status == 404:
                    return None
                if resp.status != 200:
                    raise BedolagaError(f"GET {url}: HTTP {resp.status}")
                data = await resp.json()
        return data.get("id")

    async def add_balance(self, user_id: int, amount_kopeks: int, description: str) -> None:
        url = f"{self.base_url}/users/{user_id}/balance"
        payload = {
            "amount_kopeks": amount_kopeks,
            "description": description,
            "create_transaction": True,
        }
        async with aiohttp.ClientSession(
            headers=self._headers, timeout=self._timeout
        ) as session:
            async with session.post(url, json=payload) as resp:
                if resp.status != 200:
                    raise BedolagaError(f"POST {url}: HTTP {resp.status}")
