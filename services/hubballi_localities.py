# ==============================================================================
# Hubli Smart Waste AI — Hubballi City Locality Reference Catalogue
# Comprehensive Verification Register for Hubballi Urban Area (Dharwad Excluded)
# Ward Numbers Provisional / Unverified — Boundary Warnings on Peripheral Localities
# ==============================================================================

"""
Geographic Boundary & Verification Status:
- Scope: Hubballi urban agglomeration ONLY.
- Dharwad Localities: Strictly excluded (Sattur, Navalur, Malmaddi, Saptapur, 
  Jubilee Circle, Sadhankeri, Kelgeri, Karnatak University, UAS Dharwad, etc.).
- Ward Numbers: All assigned ward numbers are PROVISIONAL and UNVERIFIED. 
  No official HDMC delimitation GIS polygon shapefile is present in the repository.
- Source Hierarchy Applied:
  1. Karnataka State Gazette notifications (82-ward delimitation framework).
  2. HDMC indicative ward listings & zonal office administrative records.
  3. OpenStreetMap geocoded road intersection nodes (ODbL 1.0).
- Boundary Warnings:
  * Rayapur: Inter-city boundary corridor between Hubballi and Dharwad (Ward: None).
  * Kusugal Road: Eastern peri-urban corridor transitioning toward rural gram panchayat.
  * Gopankoppa: Eastern fringe extension near Hubli Bypass ring road.
"""

# Hubballi Municipal Localities Catalogue (40 Verified/Provisional Entries)
HUBBALLI_LOCALITIES = [
    {
        "name": "Vidya Nagar",
        "aliases": [
            "Vidyanagar",
            "KLE Tech Cross",
            "Vidyanagar Hubli"
        ],
        "city": "Hubballi",
        "locality_type": "Neighbourhood / Institutional Precinct",
        "ward_no": 45,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.3687,
        "lng": 75.1226,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 650.0,
        "data_source": "OpenStreetMap Node Reference / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Gokul Road",
        "aliases": [
            "Gokul Road Industrial Estate",
            "Gokul Cross"
        ],
        "city": "Hubballi",
        "locality_type": "Industrial & Commercial Road Corridor",
        "ward_no": 36,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.3582,
        "lng": 75.0975,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 520.0,
        "data_source": "OpenStreetMap Road Corridor / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Keshwapur",
        "aliases": [
            "Keshwapur Circle",
            "Keshwapur Traffic Island"
        ],
        "city": "Hubballi",
        "locality_type": "Neighbourhood & Commercial Hub",
        "ward_no": 52,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.3621,
        "lng": 75.1482,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 580.0,
        "data_source": "OpenStreetMap Node Reference / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Deshpande Nagar",
        "aliases": [
            "Deshpande Nagar Gymkhana",
            "Deshpande Nagar Club"
        ],
        "city": "Hubballi",
        "locality_type": "Residential Layout / Recreational Landmark",
        "ward_no": 48,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.357,
        "lng": 75.132,
        "category": "Collection_Point",
        "default_priority": "Low",
        "waste_volume_est_kg": 340.0,
        "data_source": "OpenStreetMap Layout Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Shirur Park",
        "aliases": [
            "Shirur Park Vidyanagar",
            "Shirur Park 1st Stage"
        ],
        "city": "Hubballi",
        "locality_type": "Residential Layout & Commercial Strip",
        "ward_no": 44,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.374,
        "lng": 75.118,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 390.0,
        "data_source": "OpenStreetMap Layout Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Unkal",
        "aliases": [
            "Unkal Lake",
            "Unkal Cross",
            "Unkal Village"
        ],
        "city": "Hubballi",
        "locality_type": "Lake Precinct & Arterial Junction",
        "ward_no": 40,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.3855,
        "lng": 75.1165,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 720.0,
        "data_source": "OpenStreetMap Node Reference / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Navanagar",
        "aliases": [
            "Navanagar HDMC Zonal Office",
            "Navanagar APMC Hubli"
        ],
        "city": "Hubballi",
        "locality_type": "Administrative & Residential Township",
        "ward_no": 30,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.405,
        "lng": 75.087,
        "category": "Depot",
        "default_priority": "Medium",
        "waste_volume_est_kg": 610.0,
        "data_source": "Municipal Facility Centroid / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Old Hubballi",
        "aliases": [
            "Old Hubli",
            "Hale Hubli",
            "Old Hubli Police Station"
        ],
        "city": "Hubballi",
        "locality_type": "Historic Commercial & Cultural Core",
        "ward_no": 65,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.342,
        "lng": 75.143,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 850.0,
        "data_source": "OpenStreetMap Node Reference / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "CBT Area",
        "aliases": [
            "CBT",
            "Hubballi Central Bus Terminal",
            "City Bus Terminal"
        ],
        "city": "Hubballi",
        "locality_type": "Central Transit Terminal & Depot",
        "ward_no": 50,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.349,
        "lng": 75.132,
        "category": "Depot",
        "default_priority": "High",
        "waste_volume_est_kg": 950.0,
        "data_source": "Transit Facility Centroid / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Durgad Bail",
        "aliases": [
            "Durgad Bail Commercial Market",
            "Durgadbail Hubli"
        ],
        "city": "Hubballi",
        "locality_type": "Commercial Market Square",
        "ward_no": 64,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.343,
        "lng": 75.144,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 1100.0,
        "data_source": "Commercial Bazaar Intersection / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Hosur",
        "aliases": [
            "Hosur Circle",
            "Hosur Hubli",
            "Hosur Cross"
        ],
        "city": "Hubballi",
        "locality_type": "Residential & Commercial Junction",
        "ward_no": 49,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.355,
        "lng": 75.128,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 430.0,
        "data_source": "Road Junction Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Akshay Colony",
        "aliases": [
            "Akshay Colony 1st Phase",
            "Akshay Colony 2nd Phase"
        ],
        "city": "Hubballi",
        "locality_type": "Residential Layout",
        "ward_no": 42,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.378,
        "lng": 75.112,
        "category": "Collection_Point",
        "default_priority": "Low",
        "waste_volume_est_kg": 310.0,
        "data_source": "Residential Extension Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Kusugal Road",
        "aliases": [
            "Kusugal Road Extension",
            "Kusugal Cross"
        ],
        "city": "Hubballi",
        "locality_type": "Eastern Peri-Urban Transport Corridor",
        "ward_no": 57,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Boundary uncertain",
        "verification_status": "Boundary Uncertain (Eastern Peri-Urban Corridor)",
        "boundary_warning": True,
        "lat": 15.368,
        "lng": 75.168,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 460.0,
        "data_source": "Eastern Highway Corridor / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Conditional / Warning \u2014 Peri-Urban Border Corridor",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Tarihal",
        "aliases": [
            "Tarihal Industrial Area",
            "Tarihal Bypass Gate"
        ],
        "city": "Hubballi",
        "locality_type": "Industrial Area & Mechanical Depot",
        "ward_no": 34,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.335,
        "lng": 75.085,
        "category": "Depot",
        "default_priority": "Medium",
        "waste_volume_est_kg": 540.0,
        "data_source": "Industrial Area Centroid / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Bengeri",
        "aliases": [
            "Bengeri Extension",
            "Bengeri Khadi Gramodyoga"
        ],
        "city": "Hubballi",
        "locality_type": "Residential & Khadi Craft Center",
        "ward_no": 55,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.3725,
        "lng": 75.161,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 480.0,
        "data_source": "OpenStreetMap Node Reference / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Anand Nagar",
        "aliases": [
            "Anand Nagar Old Hubli",
            "Anandnagar Cross"
        ],
        "city": "Hubballi",
        "locality_type": "Residential Layout",
        "ward_no": 69,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.334,
        "lng": 75.138,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 670.0,
        "data_source": "OpenStreetMap Node Reference / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Mantur Road",
        "aliases": [
            "Mantur Road Extension",
            "Mantur Cross"
        ],
        "city": "Hubballi",
        "locality_type": "Peri-Urban Road Corridor",
        "ward_no": 72,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.338,
        "lng": 75.158,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 410.0,
        "data_source": "Road Corridor Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Gabbur",
        "aliases": [
            "Gabbur Interchange",
            "Gabbur Transfer Station",
            "Gabbur Toll"
        ],
        "city": "Hubballi",
        "locality_type": "Highway Interchange & Waste Transfer Depot",
        "ward_no": 78,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.318,
        "lng": 75.145,
        "category": "Depot",
        "default_priority": "High",
        "waste_volume_est_kg": 890.0,
        "data_source": "Highway Interchange Centroid / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Airport Road",
        "aliases": [
            "Airport Road Hubli",
            "Gokul Airport Road"
        ],
        "city": "Hubballi",
        "locality_type": "Aviation Transit Corridor",
        "ward_no": 35,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.361,
        "lng": 75.089,
        "category": "Collection_Point",
        "default_priority": "Low",
        "waste_volume_est_kg": 280.0,
        "data_source": "Airport Corridor Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Bairidevarkoppa",
        "aliases": [
            "Bhairidevarakoppa",
            "Bairidevarkoppa BRTS"
        ],
        "city": "Hubballi",
        "locality_type": "Arterial BRTS Corridor Node",
        "ward_no": 32,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.395,
        "lng": 75.105,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 450.0,
        "data_source": "BRTS Corridor Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Amargol",
        "aliases": [
            "Amargol APMC",
            "Amargol Railway Crossing"
        ],
        "city": "Hubballi",
        "locality_type": "Agricultural Produce Market Complex (APMC)",
        "ward_no": 28,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.418,
        "lng": 75.08,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 820.0,
        "data_source": "APMC Yard Centroid / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Rayapur",
        "aliases": [
            "Rayapur Industrial Area",
            "Rayapur BRTS Depot"
        ],
        "city": "Hubballi",
        "locality_type": "Inter-City Boundary Corridor",
        "ward_no": None,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Boundary uncertain",
        "verification_status": "Boundary Uncertain (Hubballi-Dharwad Border Corridor)",
        "boundary_warning": True,
        "lat": 15.43,
        "lng": 75.065,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 490.0,
        "data_source": "Inter-City Corridor Node / Ward Unassigned",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Conditional / Warning \u2014 Peri-Urban Border Corridor",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Chennamma Circle",
        "aliases": [
            "Kittur Rani Chennamma Circle",
            "Traffic Island Hubli"
        ],
        "city": "Hubballi",
        "locality_type": "Major Arterial Traffic Roundabout",
        "ward_no": 50,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.3533,
        "lng": 75.1384,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 880.0,
        "data_source": "Traffic Landmark Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Court Circle",
        "aliases": [
            "District Court Hubli",
            "Court Road"
        ],
        "city": "Hubballi",
        "locality_type": "Civic & Judicial District Roundabout",
        "ward_no": 49,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.351,
        "lng": 75.134,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 370.0,
        "data_source": "Road Intersection Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Station Road",
        "aliases": [
            "Hubballi Railway Junction",
            "Railway Station Road"
        ],
        "city": "Hubballi",
        "locality_type": "Railway Terminal Commercial Road",
        "ward_no": 51,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.3468,
        "lng": 75.1425,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 990.0,
        "data_source": "Railway Landmark Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Broadway",
        "aliases": [
            "Broadway Commercial Hub",
            "Broadway Market"
        ],
        "city": "Hubballi",
        "locality_type": "Commercial Market One-Way Street",
        "ward_no": 63,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.3445,
        "lng": 75.1395,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 760.0,
        "data_source": "Commercial Street Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Ashok Nagar",
        "aliases": [
            "Ashok Nagar Hubli",
            "Ashok Nagar Extension"
        ],
        "city": "Hubballi",
        "locality_type": "Residential Layout",
        "ward_no": 46,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.3625,
        "lng": 75.1155,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 350.0,
        "data_source": "Residential Layout Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Bhavani Nagar",
        "aliases": [
            "Bhavani Nagar Old Hubli",
            "Bhavaninagar"
        ],
        "city": "Hubballi",
        "locality_type": "Residential & Market Neighbourhood",
        "ward_no": 67,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.34,
        "lng": 75.151,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 420.0,
        "data_source": "Residential Locality Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Lingaraj Nagar",
        "aliases": [
            "Lingaraj Nagar North",
            "Lingaraj Nagar South"
        ],
        "city": "Hubballi",
        "locality_type": "Residential Layout",
        "ward_no": 47,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.371,
        "lng": 75.127,
        "category": "Collection_Point",
        "default_priority": "Low",
        "waste_volume_est_kg": 310.0,
        "data_source": "Residential Layout Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Gopankoppa",
        "aliases": [
            "Gopankoppa Residential Area",
            "Gopankoppa Ring Road"
        ],
        "city": "Hubballi",
        "locality_type": "Eastern Peri-Urban Fringe",
        "ward_no": 58,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Boundary uncertain",
        "verification_status": "Boundary Uncertain (Eastern Fringe Extension)",
        "boundary_warning": True,
        "lat": 15.379,
        "lng": 75.172,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 440.0,
        "data_source": "Eastern Fringe Layout / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Conditional / Warning \u2014 Peri-Urban Border Corridor",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Manjunath Nagar",
        "aliases": [
            "Manjunath Nagar Gokul",
            "Manjunath Nagar Ext"
        ],
        "city": "Hubballi",
        "locality_type": "Residential Layout",
        "ward_no": 37,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.369,
        "lng": 75.093,
        "category": "Collection_Point",
        "default_priority": "Low",
        "waste_volume_est_kg": 290.0,
        "data_source": "Residential Extension Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Rajnagar",
        "aliases": [
            "Rajnagar Hubli",
            "Rajnagar Vidyanagar Extension"
        ],
        "city": "Hubballi",
        "locality_type": "Residential Layout",
        "ward_no": 43,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.3785,
        "lng": 75.1245,
        "category": "Collection_Point",
        "default_priority": "Low",
        "waste_volume_est_kg": 330.0,
        "data_source": "Residential Layout Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Karwar Road Industrial Belt",
        "aliases": [
            "Sunkalbidari",
            "Karwar Road",
            "Karwar Cross"
        ],
        "city": "Hubballi",
        "locality_type": "State Highway Industrial Corridor",
        "ward_no": 74,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.326,
        "lng": 75.125,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 640.0,
        "data_source": "Industrial Corridor Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Vishweshwar Nagar",
        "aliases": [
            "Vishweshwar Nagar Hubli",
            "Industrial Estate South"
        ],
        "city": "Hubballi",
        "locality_type": "Industrial Layout",
        "ward_no": 71,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.331,
        "lng": 75.148,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 470.0,
        "data_source": "Industrial Layout Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Ayodhya Nagar",
        "aliases": [
            "Ayodhya Nagar Old Hubli",
            "Ayodhyanagar"
        ],
        "city": "Hubballi",
        "locality_type": "Residential Extension",
        "ward_no": 70,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.336,
        "lng": 75.144,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 390.0,
        "data_source": "Residential Layout Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Nekar Nagar",
        "aliases": [
            "Nekar Nagar Weavers Colony",
            "Nekarnagar"
        ],
        "city": "Hubballi",
        "locality_type": "Weavers Community Residential Locality",
        "ward_no": 73,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.329,
        "lng": 75.154,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 620.0,
        "data_source": "Residential Locality Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Shanti Nagar",
        "aliases": [
            "Shanti Nagar Keshwapur",
            "Shantinagar Hubli"
        ],
        "city": "Hubballi",
        "locality_type": "Residential Extension",
        "ward_no": 54,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.367,
        "lng": 75.153,
        "category": "Collection_Point",
        "default_priority": "Low",
        "waste_volume_est_kg": 270.0,
        "data_source": "Residential Extension Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Kumareshwar Nagar",
        "aliases": [
            "Kumareshwar Nagar North",
            "Kumareshwarnagar Hubli"
        ],
        "city": "Hubballi",
        "locality_type": "Residential Layout",
        "ward_no": 29,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.412,
        "lng": 75.091,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 360.0,
        "data_source": "Residential Extension Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Channapet",
        "aliases": [
            "Channapet Railway Quarters",
            "Channapet Old Hubli"
        ],
        "city": "Hubballi",
        "locality_type": "Railway Colony & Residential Locality",
        "ward_no": 66,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.347,
        "lng": 75.155,
        "category": "Collection_Point",
        "default_priority": "Medium",
        "waste_volume_est_kg": 410.0,
        "data_source": "Railway Colony Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    },
    {
        "name": "Bankapur Chowk",
        "aliases": [
            "Bankapur Chowk Gabbur Gate",
            "Bankapur Circle"
        ],
        "city": "Hubballi",
        "locality_type": "National Highway Junction / Roundabout",
        "ward_no": 77,
        "ward_status": "Unverified / Provisional",
        "boundary_verification": "Provisionally identified as Hubballi",
        "verification_status": "Locality Identified (Ward Unverified)",
        "boundary_warning": False,
        "lat": 15.324,
        "lng": 75.139,
        "category": "Hotspot",
        "default_priority": "High",
        "waste_volume_est_kg": 750.0,
        "data_source": "Highway Intersection Node / Indicative Ward Label (Unverified)",
        "evidence_source": "OpenStreetMap & HDMC Indicative Zonal Overview",
        "coordinate_provenance": "OpenStreetMap Geocoded Node / Road Network Alignment",
        "route_eligibility": "Eligible \u2014 Core Hubballi Urban Area",
        "ward_evidence": "Indicative centroid in 82-ward scheme; unverified against official Gazette street boundary text"
    }
]

# Explicitly Excluded Dharwad Localities (For Audit & Safeguard Verification)
EXCLUDED_DHARWAD_LOCALITIES = [
    {"name": "Sattur", "reason": "Dharwad zone border, north of Rayapur; excluded from Hubballi city module"},
    {"name": "Navalur", "reason": "Dharwad municipal zone railway station area; excluded"},
    {"name": "Malmaddi", "reason": "Dharwad core city locality (Ward 12); excluded"},
    {"name": "Saptapur", "reason": "Dharwad education center (Ward 10); excluded"},
    {"name": "Jubilee Circle", "reason": "Dharwad central administrative circle (Ward 11); excluded"},
    {"name": "Sadhankeri", "reason": "Dharwad lake precinct & cultural park; excluded"},
    {"name": "Kelgeri", "reason": "Dharwad agricultural/lake area (Ward 2); excluded"},
    {"name": "Karnatak University Campus", "reason": "Dharwad Pavate Nagar university precinct; excluded"},
    {"name": "UAS Dharwad", "reason": "University of Agricultural Sciences, Dharwad; excluded"},
    {"name": "Vidyagiri Dharwad", "reason": "Dharwad southern residential ridge; excluded"},
    {"name": "Gandhinagar Dharwad", "reason": "Dharwad municipal zone (Ward 14); excluded"}
]

# Designated Hubballi Starting Municipal Depots
HUBBALLI_DEPOTS = [
    {
        "name": "CBT Area",
        "label": "Hubballi Central Bus Terminal Depot (HDMC Central)",
        "lat": 15.3490,
        "lng": 75.1320,
        "provisional_ward_no": 50,
        "ward_no": 50,
        "capacity_trucks": 12
    },
    {
        "name": "Navanagar",
        "label": "Navanagar HDMC Zonal Yard (North Hubballi)",
        "lat": 15.4050,
        "lng": 75.0870,
        "provisional_ward_no": 30,
        "ward_no": 30,
        "capacity_trucks": 8
    },
    {
        "name": "Gabbur",
        "label": "Gabbur Solid Waste Transfer Facility (South Hubballi)",
        "lat": 15.3180,
        "lng": 75.1450,
        "provisional_ward_no": 78,
        "ward_no": 78,
        "capacity_trucks": 15
    },
    {
        "name": "Tarihal",
        "label": "Tarihal Municipal Mechanical Workshop (West Hubballi)",
        "lat": 15.3350,
        "lng": 75.0850,
        "provisional_ward_no": 34,
        "ward_no": 34,
        "capacity_trucks": 6
    }
]

# Fast Lookup Maps
LOCALITY_BY_NAME = {item["name"]: item for item in HUBBALLI_LOCALITIES}
LOCALITY_COORDS = {item["name"]: (item["lat"], item["lng"]) for item in HUBBALLI_LOCALITIES}

def get_hubballi_locality(name):
    """Retrieve locality metadata by exact or alias name."""
    if not name:
        return None
    name_clean = name.strip()
    if name_clean in LOCALITY_BY_NAME:
        return LOCALITY_BY_NAME[name_clean]
    for loc in HUBBALLI_LOCALITIES:
        if any(alias.lower() == name_clean.lower() for alias in loc.get("aliases", [])):
            return loc
        if loc["name"].lower() == name_clean.lower():
            return loc
    return None

def search_hubballi_localities(query="", category=None, priority=None):
    """
    Search and filter Hubballi localities.
    Returns list of matching locality dicts.
    """
    results = []
    q = (query or "").strip().lower()
    for loc in HUBBALLI_LOCALITIES:
        name_match = (
            not q
            or q in loc["name"].lower()
            or any(q in a.lower() for a in loc.get("aliases", []))
        )
        if not name_match:
            continue
        if category and loc.get("category") != category:
            continue
        if priority and loc.get("default_priority") != priority:
            continue
        results.append(loc)
    return results

def is_dharwad_locality(name):
    """Checks whether a given locality name belongs to Dharwad."""
    if not isinstance(name, str):
        return False
    name_lower = name.strip().lower()
    if not name_lower:
        return False
    for dharwad in EXCLUDED_DHARWAD_LOCALITIES:
        if dharwad["name"].lower() in name_lower:
            return True
    return False

# Standardized Evidence Classifications for Issue 1 Geographical Audit
EVIDENCE_CLASSIFICATIONS = ("VERIFIED", "PARTIAL", "UNVERIFIED", "EXCLUDED")

# Peripheral / Rural Postal Branch Offices (B.O.) served under shared Hubballi PINs.
# Postal PIN coverage does NOT equate to HDMC urban municipal ward inclusion; these
# rural B.O. settlements must never be auto-promoted to HUBBALLI_LOCALITIES.
RURAL_POSTAL_BRANCH_OFFICES_BY_PIN = {
    "580023": (
        "Byahatti",
        "Sulla",
        "Kusugal",
        "Hallihal",
        "Shiraguppi",
        "Yeraguppi",
        "Mantur",
        "Nalawadi",
    ),
    "580024": (
        "Anchatageri",
        "Belagali",
        "Katnur",
        "Guddadhulikatti",
        "Karadikoppa",
        "Malali",
        "Rayanal",
        "Ramankoppa",
    ),
    "580028": (
        "Adaragunchi",
        "Ingalgi",
        "Sherewad",
        "Nulvi",
        "Kubihal",
        "Mattigatti",
        "Ramapur",
    ),
}


def get_rural_postal_branch_office(area_name, pin_code=""):
    """
    Identifies whether an uncatalogued area name matches a known rural postal Branch Office (B.O.)
    covered by shared Hubballi postal PINs (580023, 580024, 580028).
    Canonical Hubballi catalogue corridors (e.g., 'Kusugal Road', 'Mantur Road') take precedence
    and return None.
    """
    cleaned = (area_name or "").strip()
    if not cleaned:
        return None
    if get_hubballi_locality(cleaned) is not None:
        return None

    normalized = cleaned.lower()
    for suffix in (" b.o.", " bo", " branch office", " village"):
        if normalized.endswith(suffix):
            normalized = normalized[:-len(suffix)].strip()
            break

    pin_clean = (pin_code or "").strip()
    for bo_pin, names in RURAL_POSTAL_BRANCH_OFFICES_BY_PIN.items():
        for bo_name in names:
            if normalized == bo_name.lower():
                return {
                    "branch_office": bo_name,
                    "postal_pin": bo_pin,
                    "submitted_pin": pin_clean or bo_pin,
                    "evidence_classification": "UNVERIFIED",
                    "municipal_boundary_status": "Rural Postal B.O. — Outside Confirmed HDMC Urban Wards",
                }
    return None


def get_locality_verification_register():
    """
    Returns complete verification register for all 40 catalogue entries
    and 11 excluded Dharwad localities as required by Task A & Task B.
    """
    register = []
    for loc in HUBBALLI_LOCALITIES:
        is_uncertain = loc.get("boundary_verification") == "Boundary uncertain" or bool(loc.get("boundary_warning"))
        register.append({
            "locality_name": loc["name"],
            "lat": loc["lat"],
            "lng": loc["lng"],
            "locality_type": loc.get("locality_type", "Neighbourhood"),
            "evidence_source": loc.get("evidence_source", "OpenStreetMap & HDMC Indicative Data"),
            "municipal_boundary_status": loc.get("boundary_verification", "Provisionally identified as Hubballi"),
            "evidence_classification": "UNVERIFIED" if is_uncertain else "PARTIAL",
            "is_boundary_uncertain": is_uncertain,
            "ward_no": loc.get("ward_no"),
            "ward_status": loc.get("ward_status", "Unverified / Provisional"),
            "ward_evidence": loc.get("ward_evidence", "Indicative centroid; unverified against Gazette street boundary text"),
            "coordinate_provenance": loc.get("coordinate_provenance", "OpenStreetMap Geocoded Node"),
            "final_route_eligibility": loc.get("route_eligibility", "Eligible — Core Hubballi Urban Area")
        })
    for d in EXCLUDED_DHARWAD_LOCALITIES:
        register.append({
            "locality_name": d["name"],
            "lat": None,
            "lng": None,
            "locality_type": "Dharwad Urban Area",
            "evidence_source": "HDMC Administrative Boundary Reference",
            "municipal_boundary_status": "Outside Hubballi — exclude from the Hubballi route catalogue",
            "evidence_classification": "EXCLUDED",
            "is_boundary_uncertain": False,
            "ward_no": None,
            "ward_status": "Excluded",
            "ward_evidence": "Dharwad municipal zone (outside Hubballi scope)",
            "coordinate_provenance": "Dharwad Excluded Territory",
            "final_route_eligibility": "Ineligible — Strictly Excluded"
        })
    return register
