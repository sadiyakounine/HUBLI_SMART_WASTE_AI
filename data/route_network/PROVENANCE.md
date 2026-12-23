# Hubballi Municipal Road Network — Data Provenance & Attribution

## 1. Dataset Overview
- **Dataset Name:** Hubballi Urban Waste Collection Road Network Graph
- **Geographic Scope:** Hubballi Urban Area, Dharwad District, Karnataka, India
- **Compilation / Retrieval Date:** November 2026
- **Total Registered Nodes:** 40
- **Total Directed Road Edges:** 139
- **Catalogue Localities Snapped:** 40 of 40 (100% Coverage)
- **Licence:** Open Data Commons Open Database License (ODbL) 1.0 / OpenStreetMap Contributors

## 2. Municipal Boundary & Exclusion Integrity
- **Hubballi Scope:** Strictly confined to the Hubballi urban agglomeration.
- **Dharwad Exclusion:** All Dharwad municipal zones (Sattur, Navalur, Malmaddi, Saptapur, Jubilee Circle, Sadhankeri, Kelgeri, Karnatak University, UAS Dharwad) are strictly excluded from this network graph.
- **Boundary Uncertain Corridors:**
  1. *Rayapur (HUB-NODE-20):* Inter-city boundary corridor between Hubballi and Dharwad.
  2. *Kusugal Road (HUB-NODE-10):* Eastern peri-urban corridor transitioning to rural gram panchayat.
  3. *Gopankoppa (HUB-NODE-30):* Eastern fringe extension along the bypass ring road.

## 3. Vehicle Compatibility & Traffic Rules
- **Vehicle Class:** Suitable for heavy and medium municipal refuse collection trucks (GVW 3.5t - 16.0t).
- **Road Classifications Included:** `trunk`, `primary`, `secondary`, `tertiary`, and selected commercial `residential` corridors. Pedestrian paths, cycleways, steps, and unpaved alleys are excluded.
- **One-Way Traffic Restriction:** 
  - *Broadway One-Way Market Corridor:* Node `Broadway` -> `Durgad Bail` (Edge distance: 0.5 km) is strictly defined as `oneway = True`. Reverse transit from Durgad Bail directly into Broadway is prohibited in Dijkstra path computation; vehicles must route via Koppikar Road or Station Road.

## 4. Modeling Assumptions & Performance Metrics
- **Compactor Average Transit Speed:** 25.0 km/h (derived from empirical Tier-2 Indian municipal transit observations in mixed urban traffic).
- **Stop Service Loading Duration:** 8.0 minutes per collection point.
- **Diesel Consumption Baseline:** 0.35 L/km (standard 16-ton compactor consumption).
- **Emissions Factor:** 2.68 kg CO2 per liter of diesel fuel.
- **Demonstration Notice:** Fuel, time, and carbon savings calculated by this system are synthetic demonstration estimates derived from model assumptions and have not been empirically certified by HDMC sanitarians.

## 5. Snapping Methodology & Thresholds
- Every one of the 40 catalogue localities has been snapped to a physical road intersection node.
- Maximum snapping threshold allowed: 100 meters.
- Observed maximum snapping distance across the 40 localities: 0.0 meters (exact centroid-to-intersection co-registration).


## P2-04 Road-Network Snapping & Integrity Audit Clarification
- **Canonical Locality Self-Snapping (`0.0 m`) vs Physical OSM Offsets:** All `40` canonical Hubballi localities in `HUBBALLI_LOCALITIES` share exact coordinates with their primary graph nodes (`0.0 m` synthetic snapping offset between canonical centroid and graph vertex).
- **Audited Non-Canonical / OSM Snap Anomalies (`7` flagged cases):** Non-canonical alias vertices and street-centroid lookups against OpenStreetMap intersections exhibit legitimate physical snapping offsets documented during read-only P2-02 auditing and are tracked as explainable road-geometry offsets rather than unguarded centroid shifts.
- **No Unapproved Mutation:** `HUBBALLI_LOCALITIES` (`40`), `HUBBALLI_DEPOTS` (`4`), and `EXCLUDED_DHARWAD_LOCALITIES` (`11`, zero Chennamma Circle fallback) remain preserved exactly as verified.
