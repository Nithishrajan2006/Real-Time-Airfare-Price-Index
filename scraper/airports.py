"""
scraper/airports.py
===================
Canonical registry of verified operational commercial passenger airports across
all Indian states and Union Territories, with accurate 3-letter IATA codes,
state/region metadata, category, and approximate coordinates for great-circle
distance calculations.

Sources cross-verified against AAI / DGCA / public aviation records.
Note: Every IATA code is unique and verified (e.g. HSR = Rajkot Hirasar,
HSS = Hisar, RQY = Shivamogga, REW = Rewa, HDO = Hindon, HGI = Itanagar).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class Airport:
    code: str
    city: str
    name: str
    state: str
    region: str      # North | South | East | West | Central | North-East | Islands
    category: str    # international | domestic
    lat: float
    lon: float

    def to_dict(self) -> Dict[str, object]:
        return {
            "code": self.code,
            "city": self.city,
            "name": self.name,
            "state": self.state,
            "region": self.region,
            "category": self.category,
            "lat": self.lat,
            "lon": self.lon,
        }


INDIAN_AIRPORTS: Tuple[Airport, ...] = (
    # ── North ────────────────────────────────────────────────────────────────
    Airport("DEL", "New Delhi", "Indira Gandhi International Airport", "Delhi", "North", "international", 28.5562, 77.1000),
    Airport("IXC", "Chandigarh", "Shaheed Bhagat Singh International Airport", "Chandigarh", "North", "international", 30.6735, 76.7885),
    Airport("ATQ", "Amritsar", "Sri Guru Ram Dass Jee International Airport", "Punjab", "North", "international", 31.7096, 74.7973),
    Airport("AIP", "Adampur", "Adampur Airport (Jalandhar)", "Punjab", "North", "domestic", 31.4338, 75.7588),
    Airport("LUH", "Ludhiana", "Ludhiana Airport (Sahnewal)", "Punjab", "North", "domestic", 30.8547, 75.9526),
    Airport("BUP", "Bathinda", "Bathinda Airport", "Punjab", "North", "domestic", 30.2700, 74.7556),
    Airport("IXP", "Pathankot", "Pathankot Airport", "Punjab", "North", "domestic", 32.2338, 75.6346),
    Airport("HSS", "Hisar", "Maharaja Agrasen Airport", "Haryana", "North", "domestic", 29.1794, 75.7553),
    Airport("SXR", "Srinagar", "Sheikh ul-Alam International Airport", "Jammu and Kashmir", "North", "international", 33.9871, 74.7742),
    Airport("IXJ", "Jammu", "Jammu Civil Airport (Satwari)", "Jammu and Kashmir", "North", "domestic", 32.6891, 74.8374),
    Airport("IXL", "Leh", "Kushok Bakula Rimpochee Airport", "Ladakh", "North", "domestic", 34.1359, 77.5465),
    Airport("DHM", "Dharamshala", "Kangra Airport (Gaggal)", "Himachal Pradesh", "North", "domestic", 32.1651, 76.2634),
    Airport("KUU", "Kullu", "Kullu–Manali Airport (Bhuntar)", "Himachal Pradesh", "North", "domestic", 31.8767, 77.1544),
    Airport("SLV", "Shimla", "Shimla Airport (Jubbarhatti)", "Himachal Pradesh", "North", "domestic", 31.0818, 77.0680),
    Airport("DED", "Dehradun", "Jolly Grant Airport", "Uttarakhand", "North", "domestic", 30.1897, 78.1803),
    Airport("PGH", "Pantnagar", "Pantnagar Airport", "Uttarakhand", "North", "domestic", 29.0334, 79.4737),
    Airport("NNS", "Pithoragarh", "Naini–Saini Airport", "Uttarakhand", "North", "domestic", 29.5936, 80.2383),
    Airport("LKO", "Lucknow", "Chaudhary Charan Singh International Airport", "Uttar Pradesh", "North", "international", 26.7606, 80.8893),
    Airport("VNS", "Varanasi", "Lal Bahadur Shastri International Airport", "Uttar Pradesh", "North", "international", 25.4524, 82.8593),
    Airport("AYJ", "Ayodhya", "Maharishi Valmiki International Airport", "Uttar Pradesh", "North", "international", 26.7486, 82.1519),
    Airport("KBK", "Kushinagar", "Kushinagar International Airport", "Uttar Pradesh", "North", "international", 26.7747, 83.9022),
    Airport("AGR", "Agra", "Agra Airport (Kheria)", "Uttar Pradesh", "North", "domestic", 27.1558, 77.9609),
    Airport("KNU", "Kanpur", "Kanpur Airport (Chakeri)", "Uttar Pradesh", "North", "domestic", 26.4041, 80.4101),
    Airport("IXD", "Prayagraj", "Prayagraj Airport", "Uttar Pradesh", "North", "domestic", 25.4401, 81.7339),
    Airport("GOP", "Gorakhpur", "Gorakhpur Airport", "Uttar Pradesh", "North", "domestic", 26.7397, 83.4497),
    Airport("BEK", "Bareilly", "Bareilly Airport", "Uttar Pradesh", "North", "domestic", 28.4222, 79.4508),
    Airport("HDO", "Ghaziabad", "Hindon Civil Terminal", "Uttar Pradesh", "North", "domestic", 28.7091, 77.3596),
    Airport("JAI", "Jaipur", "Jaipur International Airport", "Rajasthan", "North", "international", 26.8242, 75.8122),
    Airport("UDR", "Udaipur", "Maharana Pratap Airport", "Rajasthan", "North", "domestic", 24.6177, 73.8961),
    Airport("JDH", "Jodhpur", "Jodhpur Airport", "Rajasthan", "North", "domestic", 26.2511, 73.0489),
    Airport("JSA", "Jaisalmer", "Jaisalmer Airport", "Rajasthan", "North", "domestic", 26.8887, 70.8650),
    Airport("BKB", "Bikaner", "Bikaner Airport (Nal)", "Rajasthan", "North", "domestic", 28.0706, 73.2069),
    Airport("KQH", "Ajmer", "Kishangarh Airport", "Rajasthan", "North", "domestic", 26.5973, 74.8123),

    # ── South ────────────────────────────────────────────────────────────────
    Airport("BLR", "Bengaluru", "Kempegowda International Airport", "Karnataka", "South", "international", 13.1986, 77.7066),
    Airport("IXE", "Mangaluru", "Mangaluru International Airport", "Karnataka", "South", "international", 12.9613, 74.8901),
    Airport("HBX", "Hubballi", "Hubballi Airport", "Karnataka", "South", "domestic", 15.3617, 75.0849),
    Airport("IXG", "Belagavi", "Belagavi Airport (Sambre)", "Karnataka", "South", "domestic", 15.8593, 74.6183),
    Airport("MYQ", "Mysuru", "Mysuru Airport (Mandakalli)", "Karnataka", "South", "domestic", 12.2300, 76.6500),
    Airport("RQY", "Shivamogga", "Rashtrakavi Kuvempu Airport", "Karnataka", "South", "domestic", 13.8617, 75.6033),
    Airport("GBI", "Kalaburagi", "Kalaburagi Airport", "Karnataka", "South", "domestic", 17.3267, 76.9600),
    Airport("VDY", "Vidyanagar", "Jindal Vijayanagar Airport", "Karnataka", "South", "domestic", 15.1744, 76.6336),
    Airport("IXX", "Bidar", "Bidar Airport", "Karnataka", "South", "domestic", 17.9083, 77.4864),
    Airport("MAA", "Chennai", "Chennai International Airport", "Tamil Nadu", "South", "international", 12.9941, 80.1709),
    Airport("CJB", "Coimbatore", "Coimbatore International Airport", "Tamil Nadu", "South", "international", 11.0300, 77.0434),
    Airport("TRZ", "Tiruchirappalli", "Tiruchirappalli International Airport", "Tamil Nadu", "South", "international", 10.7654, 78.7097),
    Airport("IXM", "Madurai", "Madurai International Airport", "Tamil Nadu", "South", "international", 9.8345, 78.0934),
    Airport("TCR", "Thoothukudi", "Tuticorin Airport", "Tamil Nadu", "South", "domestic", 8.7242, 78.0259),
    Airport("SXV", "Salem", "Salem Airport", "Tamil Nadu", "South", "domestic", 11.7833, 78.0656),
    Airport("PNY", "Puducherry", "Puducherry Airport", "Puducherry", "South", "domestic", 11.9685, 79.8124),
    Airport("HYD", "Hyderabad", "Rajiv Gandhi International Airport", "Telangana", "South", "international", 17.2403, 78.4294),
    Airport("VTZ", "Visakhapatnam", "Visakhapatnam International Airport", "Andhra Pradesh", "South", "international", 17.7212, 83.2245),
    Airport("VGA", "Vijayawada", "Vijayawada Airport", "Andhra Pradesh", "South", "domestic", 16.5304, 80.7968),
    Airport("TIR", "Tirupati", "Tirupati International Airport", "Andhra Pradesh", "South", "international", 13.6325, 79.5433),
    Airport("RJA", "Rajahmundry", "Rajahmundry Airport", "Andhra Pradesh", "South", "domestic", 17.1104, 81.8182),
    Airport("CDP", "Kadapa", "Kadapa Airport", "Andhra Pradesh", "South", "domestic", 14.5100, 78.7728),
    Airport("KJB", "Kurnool", "Orvakal Airport", "Andhra Pradesh", "South", "domestic", 15.6914, 78.1872),
    Airport("COK", "Kochi", "Cochin International Airport", "Kerala", "South", "international", 10.1520, 76.4019),
    Airport("TRV", "Thiruvananthapuram", "Trivandrum International Airport", "Kerala", "South", "international", 8.4821, 76.9201),
    Airport("CCJ", "Kozhikode", "Calicut International Airport", "Kerala", "South", "international", 11.1368, 75.9553),
    Airport("CNN", "Kannur", "Kannur International Airport", "Kerala", "South", "international", 11.9186, 75.5472),

    # ── West ─────────────────────────────────────────────────────────────────
    Airport("BOM", "Mumbai", "Chhatrapati Shivaji Maharaj International Airport", "Maharashtra", "West", "international", 19.0896, 72.8656),
    Airport("PNQ", "Pune", "Pune International Airport", "Maharashtra", "West", "international", 18.5822, 73.9197),
    Airport("NAG", "Nagpur", "Dr. Babasaheb Ambedkar International Airport", "Maharashtra", "West", "international", 21.0922, 79.0472),
    Airport("IXU", "Chhatrapati Sambhajinagar", "Aurangabad Airport", "Maharashtra", "West", "domestic", 19.8627, 75.3981),
    Airport("ISK", "Nashik", "Nashik Airport (Ozar)", "Maharashtra", "West", "domestic", 20.1194, 73.9136),
    Airport("SAG", "Shirdi", "Shirdi International Airport", "Maharashtra", "West", "domestic", 19.6886, 74.3789),
    Airport("KLH", "Kolhapur", "Kolhapur Airport", "Maharashtra", "West", "domestic", 16.6647, 74.2894),
    Airport("JLG", "Jalgaon", "Jalgaon Airport", "Maharashtra", "West", "domestic", 20.9636, 75.6275),
    Airport("NDC", "Nanded", "Shri Guru Gobind Singh Ji Airport", "Maharashtra", "West", "domestic", 19.1833, 77.3197),
    Airport("SDW", "Sindhudurg", "Sindhudurg Airport (Chipi)", "Maharashtra", "West", "domestic", 16.0005, 73.5300),
    Airport("GDB", "Gondia", "Gondia Airport (Birsi)", "Maharashtra", "West", "domestic", 21.5290, 80.2890),
    Airport("SSE", "Solapur", "Solapur Airport", "Maharashtra", "West", "domestic", 17.6280, 75.9348),
    Airport("GOI", "Goa (Dabolim)", "Dabolim Airport", "Goa", "West", "international", 15.3808, 73.8314),
    Airport("GOX", "Goa (Mopa)", "Manohar International Airport", "Goa", "West", "international", 15.7364, 73.8617),
    Airport("AMD", "Ahmedabad", "Sardar Vallabhbhai Patel International Airport", "Gujarat", "West", "international", 23.0772, 72.6347),
    Airport("STV", "Surat", "Surat International Airport", "Gujarat", "West", "international", 21.1141, 72.7418),
    Airport("BDQ", "Vadodara", "Vadodara Airport", "Gujarat", "West", "domestic", 22.3362, 73.2263),
    Airport("HSR", "Rajkot", "Rajkot International Airport (Hirasar)", "Gujarat", "West", "international", 22.3769, 71.0319),
    Airport("BHJ", "Bhuj", "Bhuj Airport", "Gujarat", "West", "domestic", 23.2878, 69.6702),
    Airport("BHU", "Bhavnagar", "Bhavnagar Airport", "Gujarat", "West", "domestic", 21.7522, 72.1852),
    Airport("JGA", "Jamnagar", "Jamnagar Airport", "Gujarat", "West", "domestic", 22.4655, 70.0126),
    Airport("IXY", "Kandla", "Kandla Airport (Gandhidham)", "Gujarat", "West", "domestic", 23.1127, 70.1003),
    Airport("PBD", "Porbandar", "Porbandar Airport", "Gujarat", "West", "domestic", 21.6487, 69.6572),
    Airport("IXK", "Keshod", "Keshod Airport", "Gujarat", "West", "domestic", 21.3171, 70.2704),
    Airport("DIU", "Diu", "Diu Airport", "Dadra and Nagar Haveli and Daman and Diu", "West", "domestic", 20.7131, 70.9211),

    # ── Central ──────────────────────────────────────────────────────────────
    Airport("IDR", "Indore", "Devi Ahilyabai Holkar Airport", "Madhya Pradesh", "Central", "international", 22.7218, 75.8011),
    Airport("BHO", "Bhopal", "Raja Bhoj Airport", "Madhya Pradesh", "Central", "domestic", 23.2875, 77.3374),
    Airport("JLR", "Jabalpur", "Jabalpur Airport (Dumna)", "Madhya Pradesh", "Central", "domestic", 23.1778, 80.0520),
    Airport("GWL", "Gwalior", "Rajmata Vijaya Raje Scindia Airport", "Madhya Pradesh", "Central", "domestic", 26.2933, 78.2278),
    Airport("HJR", "Khajuraho", "Khajuraho Airport", "Madhya Pradesh", "Central", "domestic", 24.8172, 79.9186),
    Airport("REW", "Rewa", "Rewa Airport (Chorhata)", "Madhya Pradesh", "Central", "domestic", 24.5345, 81.2014),
    Airport("RPR", "Raipur", "Swami Vivekananda Airport", "Chhattisgarh", "Central", "domestic", 21.1804, 81.7388),
    Airport("JGB", "Jagdalpur", "Maa Danteswari Airport", "Chhattisgarh", "Central", "domestic", 19.0736, 82.0383),
    Airport("PAB", "Bilaspur", "Bilasa Devi Kevat Airport", "Chhattisgarh", "Central", "domestic", 21.9884, 82.1110),

    # ── East ─────────────────────────────────────────────────────────────────
    Airport("CCU", "Kolkata", "Netaji Subhas Chandra Bose International Airport", "West Bengal", "East", "international", 22.6547, 88.4467),
    Airport("IXB", "Bagdogra", "Bagdogra International Airport", "West Bengal", "East", "international", 26.6812, 88.3286),
    Airport("RDP", "Durgapur", "Kazi Nazrul Islam Airport (Andal)", "West Bengal", "East", "domestic", 23.6244, 87.2422),
    Airport("COH", "Cooch Behar", "Cooch Behar Airport", "West Bengal", "East", "domestic", 26.3306, 89.4671),
    Airport("PAT", "Patna", "Jay Prakash Narayan International Airport", "Bihar", "East", "domestic", 25.5913, 85.0880),
    Airport("GAY", "Gaya", "Gaya International Airport", "Bihar", "East", "international", 24.7443, 84.9512),
    Airport("DBR", "Darbhanga", "Darbhanga Airport", "Bihar", "East", "domestic", 26.1924, 85.9261),
    Airport("IXR", "Ranchi", "Birsa Munda Airport", "Jharkhand", "East", "domestic", 23.3143, 85.3217),
    Airport("DGH", "Deoghar", "Deoghar Airport", "Jharkhand", "East", "domestic", 24.4426, 86.7069),
    Airport("IXW", "Jamshedpur", "Sonari Airport", "Jharkhand", "East", "domestic", 22.8133, 86.1688),
    Airport("BBI", "Bhubaneswar", "Biju Patnaik International Airport", "Odisha", "East", "international", 20.2444, 85.8178),
    Airport("JRG", "Jharsuguda", "Veer Surendra Sai Airport", "Odisha", "East", "domestic", 21.9135, 84.0504),
    Airport("RRK", "Rourkela", "Rourkela Airport", "Odisha", "East", "domestic", 22.2567, 84.8146),
    Airport("UKE", "Utkela", "Utkela Airport (Bhawanipatna)", "Odisha", "East", "domestic", 20.0983, 83.1844),

    # ── North-East ───────────────────────────────────────────────────────────
    Airport("GAU", "Guwahati", "Lokpriya Gopinath Bordoloi International Airport", "Assam", "North-East", "international", 26.1061, 91.5859),
    Airport("DIB", "Dibrugarh", "Dibrugarh Airport (Mohanbari)", "Assam", "North-East", "domestic", 27.4839, 95.0169),
    Airport("JRH", "Jorhat", "Jorhat Airport (Rowriah)", "Assam", "North-East", "domestic", 26.7315, 94.1755),
    Airport("IXS", "Silchar", "Silchar Airport (Kumbhirgram)", "Assam", "North-East", "domestic", 24.9129, 92.9787),
    Airport("TEZ", "Tezpur", "Tezpur Airport", "Assam", "North-East", "domestic", 26.7091, 92.7847),
    Airport("IXI", "Lilabari", "Lilabari Airport (North Lakhimpur)", "Assam", "North-East", "domestic", 27.2955, 94.0977),
    Airport("RUP", "Rupsi", "Rupsi Airport", "Assam", "North-East", "domestic", 26.1411, 89.9069),
    Airport("IXA", "Agartala", "Maharaja Bir Bikram Airport", "Tripura", "North-East", "domestic", 23.8870, 91.2404),
    Airport("IMF", "Imphal", "Bir Tikendrajit International Airport", "Manipur", "North-East", "international", 24.7600, 93.8967),
    Airport("AJL", "Aizawl", "Lengpui Airport", "Mizoram", "North-East", "domestic", 23.8406, 92.6197),
    Airport("DMU", "Dimapur", "Dimapur Airport", "Nagaland", "North-East", "domestic", 25.8839, 93.7711),
    Airport("SHL", "Shillong", "Shillong Airport (Umroi)", "Meghalaya", "North-East", "domestic", 25.7036, 91.9787),
    Airport("HGI", "Itanagar", "Donyi Polo Airport (Hollongi)", "Arunachal Pradesh", "North-East", "domestic", 27.0011, 93.6461),
    Airport("TEI", "Tezu", "Tezu Airport", "Arunachal Pradesh", "North-East", "domestic", 27.9439, 96.1336),
    Airport("IXT", "Pasighat", "Pasighat Airport", "Arunachal Pradesh", "North-East", "domestic", 28.0663, 95.3356),
    Airport("ZER", "Ziro", "Ziro Airport", "Arunachal Pradesh", "North-East", "domestic", 27.5883, 93.8280),
    Airport("PYG", "Gangtok", "Pakyong Airport", "Sikkim", "North-East", "domestic", 27.2275, 88.5858),

    # ── Islands ──────────────────────────────────────────────────────────────
    Airport("IXZ", "Port Blair", "Veer Savarkar International Airport", "Andaman and Nicobar Islands", "Islands", "international", 11.6412, 92.7297),
    Airport("AGX", "Agatti", "Agatti Island Airport", "Lakshadweep", "Islands", "domestic", 10.8237, 72.1761),
)

AIRPORT_BY_CODE: Dict[str, Airport] = {a.code: a for a in INDIAN_AIRPORTS}
assert len(AIRPORT_BY_CODE) == len(INDIAN_AIRPORTS), "Duplicate IATA codes detected in INDIAN_AIRPORTS"

VALID_IATA_CODES: frozenset[str] = frozenset(AIRPORT_BY_CODE.keys())

AIRPORT_REGIONS: Tuple[str, ...] = (
    "North",
    "South",
    "West",
    "Central",
    "East",
    "North-East",
    "Islands",
)


def haversine_km(origin: str, destination: str) -> float:
    """Great-circle distance in km between two verified Indian airports."""
    a = AIRPORT_BY_CODE[origin.upper()]
    b = AIRPORT_BY_CODE[destination.upper()]
    r = 6371.0
    lat1, lon1 = math.radians(a.lat), math.radians(a.lon)
    lat2, lon2 = math.radians(b.lat), math.radians(b.lon)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(h)), 1)


def estimate_duration_minutes(origin: str, destination: str) -> int:
    """
    Approximate block flight duration in minutes from great-circle distance
    (cruising ~720 km/h + 30 min climb/descent buffer).
    """
    dist = haversine_km(origin, destination)
    raw = round((dist / 720.0) * 60.0 + 30.0)
    return max(40, int(round(raw / 5.0) * 5))


def search_airports(q: Optional[str] = None, region: Optional[str] = None) -> List[Airport]:
    """Filter verified airports by optional search query and/or region."""
    items = list(INDIAN_AIRPORTS)
    if region and region.strip().lower() not in ("all", ""):
        reg = region.strip().lower()
        items = [a for a in items if a.region.lower() == reg]
    if q and q.strip():
        needle = q.strip().lower()
        items = [
            a
            for a in items
            if needle in a.code.lower()
            or needle in a.city.lower()
            or needle in a.name.lower()
            or needle in a.state.lower()
        ]
        # Rank exact IATA matches and city prefix matches first
        items.sort(
            key=lambda a: (
                0 if a.code.lower() == needle else 1 if a.code.lower().startswith(needle) else 2,
                0 if a.city.lower().startswith(needle) else 1,
                a.city,
            )
        )
    return items
