"""Anonymous, per-call Google country-version check for the Antigravity adapter."""
import asyncio
import gzip
import html
from http.client import HTTPException, HTTPSConnection
import re
import zlib

from urllib.parse import urlparse

from .api_providers import load_proxy, resolve_proxy_url

# English country labels (CLDR + aliases). Availability snapshot checked 2026-12-22:
# https://antigravity.google/docs/faq/ (geographical availability, not plan eligibility).
# The page is a signal only. Never treat a previous country as permission for a new turn.
_ALLOWED = frozenset(name for line in """
Albania|Algeria|American Samoa|Angola|Anguilla|Antarctica|Antigua & Barbuda|Antigua and Barbuda
Argentina|Armenia|Aruba|Australia|Austria|Azerbaijan|Bahamas|Bahrain|Bangladesh|Barbados|Belgium
Belize|Benin|Bermuda|Bhutan|Bolivia|Bosnia & Herzegovina|Bosnia and Herzegovina|Botswana|Brazil
British Indian Ocean Territory|British Virgin Islands|Brunei|Bulgaria|Burkina Faso|Burundi
Cabo Verde|Cambodia|Cameroon|Canada|Cape Verde|Caribbean Netherlands|Cayman Islands
Central African Republic|Chad|Chile|Christmas Island|Cocos (Keeling) Islands|Colombia|Comoros
Congo - Brazzaville|Congo - Kinshasa|Cook Islands|Costa Rica|Cote d'Ivoire|Croatia|Curaçao|Cyprus
Czech Republic|Czechia|Côte d'Ivoire|Côte d’Ivoire|Democratic Republic of the Congo|Denmark
Djibouti|Dominica|Dominican Republic|Ecuador|Egypt|El Salvador|Equatorial Guinea|Eritrea|Estonia
Eswatini|Ethiopia|Falkland Islands|Falkland Islands (Islas Malvinas)|Faroe Islands|Fiji|Finland
France|Gabon|Gambia|Georgia|Germany|Ghana|Gibraltar|Greece|Greenland|Grenada|Guam|Guatemala
Guernsey|Guinea|Guinea-Bissau|Guyana|Haiti|Heard & McDonald Islands|Heard Island
Heard and McDonald Islands|Honduras|Hong Kong|Hong Kong SAR|Hong Kong SAR China|Hungary|Iceland
India|Indonesia|Iraq|Ireland|Isle of Man|Israel|Italy|Ivory Coast|Jamaica|Japan|Jersey|Jordan
Kazakhstan|Kenya|Kiribati|Korea, South|Kosovo|Kuwait|Kyrgyzstan|Laos|Latvia|Lebanon|Lesotho
Liberia|Libya|Liechtenstein|Lithuania|Luxembourg|Macao|Macao SAR China|Macau|Madagascar|Malawi
Malaysia|Maldives|Mali|Malta|Marshall Islands|Mauritania|Mauritius|Mexico|Micronesia|Mongolia
Montenegro|Montserrat|Morocco|Mozambique|Namibia|Nauru|Nepal|Netherlands|New Caledonia
New Zealand|Nicaragua|Niger|Nigeria|Niue|Norfolk Island|North Macedonia|Northern Mariana Islands
Norway|Oman|Pakistan|Palau|Palestine|Palestinian Territories|Panama|Papua New Guinea|Paraguay
Peru|Philippines|Pitcairn Islands|Poland|Portugal|Puerto Rico|Qatar|Republic of Korea
Republic of the Congo|Romania|Rwanda|Saint Barthélemy|Saint Helena|Saint Kitts and Nevis
Saint Lucia|Saint Pierre and Miquelon|Saint Vincent and Grenadines
Saint Vincent and the Grenadines|Samoa|Saudi Arabia|Senegal|Serbia|Seychelles|Sierra Leone
Singapore|Slovakia|Slovenia|Solomon Islands|Somalia|South Africa|South Georgia
South Georgia & South Sandwich Islands|South Georgia and South Sandwich Islands|South Korea
South Sudan|Spain|Sri Lanka|St. Barthélemy|St. Helena|St. Kitts & Nevis|St. Lucia
St. Pierre & Miquelon|St. Vincent & Grenadines|Sudan|Suriname|Sweden|Switzerland
São Tomé & Príncipe|São Tomé and Príncipe|Taiwan|Tajikistan|Tanzania|Thailand|The Bahamas
The Gambia|Timor-Leste|Togo|Tokelau|Tonga|Trinidad & Tobago|Trinidad and Tobago|Tunisia|Turkey
Turkmenistan|Turks & Caicos Islands|Turks and Caicos Islands|Tuvalu|Türkiye|U.S. Outlying Islands
U.S. Virgin Islands|Uganda|Ukraine|United Arab Emirates|United Kingdom|United States
United States of America|Uruguay|Uzbekistan|Vanuatu|Venezuela|Viet Nam|Vietnam|Wallis & Futuna
Wallis and Futuna|Western Sahara|Yemen|Zambia|Zimbabwe
""".strip().splitlines() for name in line.split("|"))
_CHINA = {"China", "China mainland", "Mainland China", "China (Mainland)", "People's Republic of China"}
BLOCKED = "Google 将当前出口识别为中国大陆（China），不在 Antigravity 支持范围内。已停止调用，未发送任务。请检查代理出口后重试。"
UNKNOWN = "无法确认 Google 出口地区。已停止调用，未发送任务。请检查代理连接，稍后重试。"
TIMED_OUT = "Google 出口地区检测超时。已停止调用，未发送任务。请检查代理连接后重试。"
UNLISTED = "Google 出口地区未通过 Antigravity 支持范围检查。已停止调用，未发送任务。请核对出口地区和支持名单。"
MESSAGES = (BLOCKED, UNKNOWN, TIMED_OUT, UNLISTED)
_LIMIT = 1536 * 1024
_LABEL = re.compile(
    r"""<a\b[^>]{0,2048}\bdata-name=["']country-version["'][^>]{0,2048}>"""
    r"\s*Country version:\s*</a>\s*([^<>]{1,120}?)\s*</p>", re.I)


class RegionError(RuntimeError):
    """Use fixed messages only. Never surface proxy/server response bodies."""


def _parse(document):
    labels = _LABEL.findall(document)
    if len(labels) != 1:
        raise RegionError(UNKNOWN)
    name = " ".join(html.unescape(labels[0]).split())
    if name in _CHINA:
        raise RegionError(BLOCKED)
    if name not in _ALLOWED:
        raise RegionError(UNLISTED)
    return name


def _read_country(root=None):
    # Uses the user's configured proxy (or direct connection). No cookies,
    # credentials, account data, or project content leave the machine.
    proxy_url = resolve_proxy_url(root)
    if proxy_url:
        parsed = urlparse(proxy_url)
        conn = HTTPSConnection(parsed.hostname, parsed.port, timeout=8)
    else:
        conn = HTTPSConnection("policies.google.com", 443, timeout=8)
    try:
        if proxy_url:
            conn.set_tunnel("policies.google.com", 443)
        conn.request("GET", "/terms?hl=en", headers={
            "Accept": "text/html", "Accept-Encoding": "gzip", "Cache-Control": "no-cache",
        })
        with conn.getresponse() as response:
            encoding = response.getheader("Content-Encoding", "identity").lower()
            if (response.status != 200 or response.headers.get_content_type() != "text/html"
                    or encoding not in ("identity", "gzip")):
                raise RegionError(UNKNOWN)
            if encoding == "gzip":
                with gzip.GzipFile(fileobj=response, mode="rb") as decoded:
                    raw = decoded.read(_LIMIT + 1)
            else:
                raw = response.read(_LIMIT + 1)
            if len(raw) > _LIMIT:
                raise RegionError(UNKNOWN)
            return _parse(raw.decode("utf-8"))
    except TimeoutError:
        raise RegionError(TIMED_OUT) from None
    except (OSError, HTTPException, UnicodeError, EOFError, zlib.error):
        raise RegionError(UNKNOWN) from None
    finally:
        conn.close()


async def require_region(root=None):
    if not load_proxy(root).get("regionCheck", False):
        return ""
    try:
        return await asyncio.wait_for(asyncio.to_thread(_read_country, root), timeout=12)
    except TimeoutError:
        raise RegionError(TIMED_OUT) from None
