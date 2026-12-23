// ==============================================================================
// Hubli Smart Waste AI — Frontend Interactivity, Leaflet Maps & Chart.js Engine
// Designed for Academic Viva & HDMC Municipal Demonstration
// ==============================================================================

// Trilingual Dictionary for Hubballi Multilingual Support (English, Kannada, Hindi)
const TRANSLATIONS = {
    en: {
        app_title: "Hubli Smart Waste AI",
        welcome_hero: "Cleaner Streets Start with Better Information",
        welcome_sub: "Real-time AI monitoring, smart bins, and green city development for Hubballi, Karnataka.",
        total_reports: "Total Complaints",
        open_reports: "Pending Cleanup",
        smart_bins: "Active Smart Bins",
        green_sites: "Green Hubballi Sites",
        report_now: "Report Garbage Incident",
        track_status: "Track Complaint Status",
        recent_complaints: "Recent Garbage Reports",
        hotspots: "Garbage Accumulation Hotspots",
        map_title: "Hubballi Geographic Cleanliness & Hotspot Map"
    },
    kn: {
        app_title: "ಹುಬ್ಬಳ್ಳಿ ಸ್ಮಾರ್ಟ್ ತ್ಯಾಜ್ಯ ಎಐ",
        welcome_hero: "ಸ್ವಚ್ಛ ರಸ್ತೆಗಳು ಉತ್ತಮ ಮಾಹಿತಿಯಿಂದ ಪ್ರಾರಂಭವಾಗುತ್ತವೆ",
        welcome_sub: "ಹುಬ್ಬಳ್ಳಿ ನಗರಕ್ಕೆ ನೈಜ ಸಮಯದ ಎಐ ತ್ಯಾಜ್ಯ ನಿರ್ವಹಣೆ, ಸ್ಮಾರ್ಟ್ ಕಸದ ತೊಟ್ಟಿಗಳು ಮತ್ತು ಹಸಿರು ನಗರ ಯೋಜನೆ.",
        total_reports: "ಒಟ್ಟು ದೂರುಗಳು",
        open_reports: "ಬಾಕಿ ಇರುವ ಸ್ವಚ್ಛತೆ",
        smart_bins: "ಸ್ಮಾರ್ಟ್ ಕಸದ ತೊಟ್ಟಿಗಳು",
        green_sites: "ಹಸಿರು ಹುಬ್ಬಳ್ಳಿ ತಾಣಗಳು",
        report_now: "ಕಸದ ದೂರು ದಾಖಲಿಸಿ",
        track_status: "ದೂರಿನ ಸ್ಥಿತಿ ತಿಳಿಯಿರಿ",
        recent_complaints: "ಇತ್ತೀಚಿನ ಕಸದ ದೂರುಗಳು",
        hotspots: "ಕಸ ಸಂಗ್ರಹಣಾ ಹಾಟ್‌ಸ್ಪಾಟ್‌ಗಳು",
        map_title: "ಹುಬ್ಬಳ್ಳಿ ಭೌಗೋಳಿಕ ಸ್ವಚ್ಛತೆ ನಕ್ಷೆ"
    },
    hi: {
        app_title: "हुबली स्मार्ट वेस्ट एआई",
        welcome_hero: "स्वच्छ सड़कों की शुरुआत बेहतर जानकारी से होती है",
        welcome_sub: "हुबली, कर्नाटक के लिए वास्तविक समय एआई निगरानी, स्मार्ट डस्टबिन और हरित शहर विकास।",
        total_reports: "कुल शिकायतें",
        open_reports: "लंबित सफाई",
        smart_bins: "सक्रिय स्मार्ट डिब्बे",
        green_sites: "हरित हुबली स्थल",
        report_now: "कचरे की शिकायत दर्ज करें",
        track_status: "शिकायत की स्थिति जांचें",
        recent_complaints: "हाल की शिकायतें",
        hotspots: "कचरा संचय हॉटस्पॉट",
        map_title: "हुबली भौगोलिक स्वच्छता मानचित्र"
    }
};

function switchLanguage(lang) {
    localStorage.setItem("hdmc_lang", lang);
    const dict = TRANSLATIONS[lang] || TRANSLATIONS.en;
    document.querySelectorAll("[data-i18n]").forEach(el => {
        const key = el.getAttribute("data-i18n");
        if (dict[key]) {
            el.innerText = dict[key];
        }
    });
    const langSelect = document.getElementById("langSelector");
    if (langSelect) langSelect.value = lang;
}

// ------------------------------------------------------------------------------
// 1. Leaflet Interactive Map Initialization & Client-Side Filtering
// ------------------------------------------------------------------------------
let hdmcMap = null;
let mapMarkersLayer = null;
let cachedMapData = null; // In-memory cache for zero-network instantaneous filtering

// Hubballi Municipal Bounding Box (Strict Scope Enforcement)
const HUBBALLI_BOUNDS = {
    minLat: 15.2500,
    maxLat: 15.4500,
    minLng: 75.0500,
    maxLng: 75.2200
};

function getPageCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
}

// Reliable HTML Escaping Helper to Prevent XSS
function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(new RegExp('"', 'g'), "&quot;")
        .replace(new RegExp("'", 'g'), "&#039;");
}

function isInsideHubballi(lat, lng) {
    return (!isNaN(lat) && !isNaN(lng) && lat !== 0 && lng !== 0 &&
            lat >= HUBBALLI_BOUNDS.minLat && lat <= HUBBALLI_BOUNDS.maxLat &&
            lng >= HUBBALLI_BOUNDS.minLng && lng <= HUBBALLI_BOUNDS.maxLng);
}

function initHubballiMap(mapElementId = "hubliMap") {
    const mapEl = document.getElementById(mapElementId);
    if (!mapEl || typeof L === "undefined") return;

    // Centered on Hubballi City Center (Kittur Chennamma Circle area)
    const hubliCenter = [15.3533, 75.1384];
    hdmcMap = L.map(mapElementId).setView(hubliCenter, 13);

    // Free OpenStreetMap Tile Layer
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors | HDMC Prototype',
        maxZoom: 18
    }).addTo(hdmcMap);

    mapMarkersLayer = L.layerGroup().addTo(hdmcMap);

    // Bind Client-Side Filter Event Listeners
    setupMapFilterControls();

    // Fetch and render live pins for complaints, smart bins, and vehicles
    loadMapGeoData();
}

function setupMapFilterControls() {
    const filterIds = ["mapFilterStatus", "mapFilterPriority", "mapFilterCategory",
                       "layerToggleReports", "layerToggleBins", "layerToggleVehicles"];
    filterIds.forEach(id => {
        const el = document.getElementById(id);
        if (el) {
            el.addEventListener("change", applyMapFilters);
        }
    });

    const resetBtn = document.getElementById("resetMapFiltersBtn");
    if (resetBtn) {
        resetBtn.addEventListener("click", resetMapFilters);
    }
}

function resetMapFilters() {
    const statusSelect = document.getElementById("mapFilterStatus");
    const priSelect = document.getElementById("mapFilterPriority");
    const catSelect = document.getElementById("mapFilterCategory");
    const toggleRep = document.getElementById("layerToggleReports");
    const toggleBins = document.getElementById("layerToggleBins");
    const toggleVeh = document.getElementById("layerToggleVehicles");

    if (statusSelect) statusSelect.value = "all";
    if (priSelect) priSelect.value = "all";
    if (catSelect) catSelect.value = "all";
    if (toggleRep) toggleRep.checked = true;
    if (toggleBins) toggleBins.checked = true;
    if (toggleVeh) toggleVeh.checked = true;

    applyMapFilters();
}

function loadMapGeoData() {
    if (!hdmcMap || !mapMarkersLayer) return;

    fetch("/api/map-data")
        .then(res => res.json())
        .then(data => {
            // Cache data in-memory to enable fast client-side filtering without extra network requests
            cachedMapData = data || { reports: [], bins: [], vehicles: [], localities: [] };
            applyMapFilters();
            if (typeof updateDashboardCharts === "function") {
                updateDashboardCharts(cachedMapData.reports);
            }
        })
        .catch(err => {
            console.error("Error loading map geo data:", err);
            const alertEl = document.getElementById("mapNoResultsAlert");
            if (alertEl) {
                alertEl.style.display = "block";
                alertEl.innerHTML = "⚠️ Network notice: Telemetry data could not be retrieved from local API.";
            }
        });
}

function applyMapFilters() {
    if (!hdmcMap || !mapMarkersLayer || !cachedMapData) return;

    mapMarkersLayer.clearLayers();

    // Read Active Filter Values
    const statusFilter = (document.getElementById("mapFilterStatus")?.value || "all");
    const priFilter = (document.getElementById("mapFilterPriority")?.value || "all");
    const catFilter = (document.getElementById("mapFilterCategory")?.value || "all");
    const showReports = document.getElementById("layerToggleReports") ? document.getElementById("layerToggleReports").checked : true;
    const showBins = document.getElementById("layerToggleBins") ? document.getElementById("layerToggleBins").checked : true;
    const showVehicles = document.getElementById("layerToggleVehicles") ? document.getElementById("layerToggleVehicles").checked : true;

    let visibleReportsCount = 0;
    let unmappedCount = 0;
    let clusterCount = 0;
    const filteredReports = [];

    // 1. Filter and Group Garbage Reports
    if (showReports && cachedMapData.reports) {
        const coordinateGroups = {};

        cachedMapData.reports.forEach(r => {
            const lat = parseFloat(r.latitude);
            const lng = parseFloat(r.longitude);

            // Coordinate Safety: Exclude unmapped, invalid or out-of-boundary locations from plotting
            if (!isInsideHubballi(lat, lng)) {
                unmappedCount++;
                return;
            }

            // Client-side multi-attribute matching
            const matchStatus = (statusFilter === "all" || r.status === statusFilter);
            const matchPriority = (priFilter === "all" || r.priority === priFilter);
            const matchCategory = (catFilter === "all" || r.waste_category === catFilter);

            if (matchStatus && matchPriority && matchCategory) {
                visibleReportsCount++;
                filteredReports.push(r);
                // Group by coordinate grid (approx ~11m precision for identical locality centroids)
                const coordKey = `${lat.toFixed(4)},${lng.toFixed(4)}`;
                if (!coordinateGroups[coordKey]) {
                    coordinateGroups[coordKey] = [];
                }
                coordinateGroups[coordKey].push(r);
            }
        });

        // Render Coordinate Groups (Lightweight Native Leaflet Clustering)
        Object.entries(coordinateGroups).forEach(([coordKey, group]) => {
            const [latStr, lngStr] = coordKey.split(",");
            const lat = parseFloat(latStr);
            const lng = parseFloat(lngStr);

            if (group.length === 1) {
                // CASE A: Single Complaint Marker with Status-Specific Visual Style
                const r = group[0];
                const marker = renderSingleComplaintMarker(r, lat, lng);
                marker.addTo(mapMarkersLayer);
            } else {
                // CASE B: Multi-Complaint Cluster (Stacked Centroids / Hotspots)
                clusterCount++;
                const clusterMarker = renderClusterMarker(group, lat, lng);
                clusterMarker.addTo(mapMarkersLayer);
            }
        });
    }

    // 2. Smart Bins Layer (Simulated IoT Telemetry)
    let visibleBinsCount = 0;
    if (showBins && cachedMapData.bins) {
        cachedMapData.bins.forEach(b => {
            const lat = parseFloat(b.latitude);
            const lng = parseFloat(b.longitude);
            if (!isInsideHubballi(lat, lng)) return;

            visibleBinsCount++;
            const rawFill = b.fill_level_percent;
            const parsedFill = (rawFill !== undefined && rawFill !== null && rawFill !== "") ? parseFloat(rawFill) : NaN;
            const hasFill = Number.isFinite(parsedFill);
            let color = hasFill ? "#10b981" : "#64748b"; // Normal (<=60%) or Missing/Unknown
            if (hasFill && parsedFill > 85) color = "#dc2626"; // Red (Overflowing)
            else if (hasFill && parsedFill > 60) color = "#f59e0b"; // Yellow (High)

            const marker = L.circleMarker([lat, lng], {
                radius: 9,
                fillColor: color,
                color: "#0f172a",
                weight: 2,
                fillOpacity: 0.85
            }).addTo(mapMarkersLayer);

            const safeBinCode = escapeHtml(b.bin_code || "N/A");
            const safeLocName = escapeHtml(b.location_name || "Location not specified");
            const safeBinArea = escapeHtml(b.area || "Hubballi");
            const safeFill = hasFill ? `${escapeHtml(parsedFill)}%` : "N/A";
            const safeBinStatus = escapeHtml(b.status || "Active");
            const safeWasteType = escapeHtml(b.waste_type || "General");
            const safeDataLabel = escapeHtml(b.data_label || "Simulated IoT Sensor (Demonstration Data)");

            marker.bindPopup(`
                <div style="font-family: sans-serif; font-size: 12px; line-height: 1.4;">
                    <strong style="color: ${color};">🗑 Smart Bin: ${safeBinCode}</strong><br>
                    <b>Location:</b> ${safeLocName} (${safeBinArea})<br>
                    <b>Fill Level:</b> ${safeFill} (${safeBinStatus})<br>
                    <b>Waste Stream:</b> ${safeWasteType}<br>
                    <span class="badge" style="background: #e2e8f0; color: #334155; font-size: 10px; margin-top: 4px; display: inline-block;">
                        ℹ️ ${safeDataLabel}
                    </span>
                </div>
            `);
        });
    }

    // 3. Collection Vehicles Layer (Provenance-separated: Simulated Demo vs Verified Device Telemetry)
    let visibleVehiclesCount = 0;
    if (showVehicles && cachedMapData.vehicles) {
        cachedMapData.vehicles.forEach(v => {
            const lat = parseFloat(v.current_lat);
            const lng = parseFloat(v.current_lng);
            if (!isInsideHubballi(lat, lng)) return;

            visibleVehiclesCount++;
            const marker = L.marker([lat, lng]).addTo(mapMarkersLayer);
            const safeVehNum = escapeHtml(v.vehicle_number || v.vehicle_no || "N/A");
            const safeSector = escapeHtml(v.assigned_area || v.assigned_locality || "Hubballi Urban");
            const safeVehStatus = escapeHtml(v.vehicle_status || v.status || "Operational");
            const rawLoad = v.load_status_percent;
            const parsedLoad = (rawLoad !== undefined && rawLoad !== null && rawLoad !== "") ? parseFloat(rawLoad) : NaN;
            const safePayloadText = Number.isFinite(parsedLoad) ? `${escapeHtml(parsedLoad)}% payload` : "Payload N/A";
            const isSim = (v.is_simulated !== undefined) ? Boolean(v.is_simulated) : true;
            const safeVehLabel = escapeHtml(
                v.data_label || (isSim ? "Simulated Fleet Telemetry (Demonstration Data)" : "Verified Device Telemetry")
            );
            const badgeBg = isSim ? "#e2e8f0" : "#dcfce7";
            const badgeColor = isSim ? "#334155" : "#166534";

            marker.bindPopup(`
                <div style="font-family: sans-serif; font-size: 12px; line-height: 1.4;">
                    <strong style="color: #059669;">🚛 Municipal Collection Unit: ${safeVehNum}</strong><br>
                    <b>Assigned Sector:</b> ${safeSector}<br>
                    <b>Operational Status:</b> ${safeVehStatus} (${safePayloadText})<br>
                    <span class="badge" style="background: ${badgeBg}; color: ${badgeColor}; font-size: 10px; margin-top: 4px; display: inline-block;">
                        ℹ️ ${safeVehLabel}
                    </span>
                </div>
            `);
        });
    }

    // Update UI Dynamic Counters & Feedback Strips
    const repCountEl = document.getElementById("visibleComplaintsCount");
    if (repCountEl) repCountEl.innerText = visibleReportsCount;

    const clusterCountEl = document.getElementById("activeClustersCount");
    if (clusterCountEl) clusterCountEl.innerText = clusterCount;

    const unmappedNotice = document.getElementById("unmappedNotice");
    const unmappedCountEl = document.getElementById("unmappedComplaintsCount");
    if (unmappedNotice && unmappedCountEl) {
        unmappedCountEl.innerText = unmappedCount;
        unmappedNotice.style.display = (unmappedCount > 0) ? "block" : "none";
    }

    // Empty-state notification
    const totalVisible = visibleReportsCount + visibleBinsCount + visibleVehiclesCount;
    const alertEl = document.getElementById("mapNoResultsAlert");
    if (alertEl) {
        alertEl.style.display = (totalVisible === 0) ? "block" : "none";
    }

    // Phase 4: Dynamically update Hotspot Intelligence and Decision Support
    if (typeof renderHotspotIntelligence === "function") {
        renderHotspotIntelligence(filteredReports);
    }
}

// Helper: Render Single Complaint Marker with Status & Priority Encodings
function renderSingleComplaintMarker(r, lat, lng) {
    const priorityColors = {
        "Urgent": "#dc2626",
        "High": "#ea580c",
        "Medium": "#0284c7",
        "Low": "#64748b"
    };
    const priColor = priorityColors[r.priority] || "#0284c7";

    // Supported Statuses: 'Reported', 'Under Review', 'Cleaning Assigned', 'In Progress', 'Resolved'
    let strokeColor = "#ffffff";
    let fillColor = priColor;
    let weight = 2;
    let radius = 8;
    let opacity = 1.0;
    let fillOpacity = 0.9;
    let dashArray = null;

    if (r.status === "Resolved") {
        // Resolved complaints are styled with green ring & mint fill; NEVER as active hotspots
        strokeColor = "#10b981";
        fillColor = "#ecfdf5";
        weight = 2;
        radius = 7;
        opacity = 0.75;
        fillOpacity = 0.8;
    } else if (r.status === "In Progress") {
        strokeColor = "#f97316";
        dashArray = "2, 3";
        weight = 3;
        radius = 9;
    } else if (r.status === "Cleaning Assigned") {
        strokeColor = "#6366f1";
        weight = 3;
        radius = 9;
    } else if (r.status === "Under Review") {
        strokeColor = "#f59e0b";
        weight = 3;
        radius = 8;
    } else if (r.status === "Reported") {
        strokeColor = "#ffffff";
        fillColor = priColor;
        weight = 2;
        radius = 8;
    }

    const marker = L.circleMarker([lat, lng], {
        radius: radius,
        fillColor: fillColor,
        color: strokeColor,
        weight: weight,
        opacity: opacity,
        fillOpacity: fillOpacity,
        dashArray: dashArray
    });

    const isResolved = (r.status === "Resolved");
    const statusBadgeColor = isResolved ? "#10b981" : (r.status === "In Progress" ? "#f97316" : (r.status === "Cleaning Assigned" ? "#6366f1" : (r.status === "Under Review" ? "#f59e0b" : "#dc2626")));

    const safeReportId = (r.report_id !== undefined && r.report_id !== null) ? escapeHtml(r.report_id) : "N/A";
    const safeStatus = escapeHtml(r.status || "Unknown");
    const safeLocation = escapeHtml(r.location || "Location not provided");
    const safeArea = escapeHtml(r.area || "Hubballi (provisional locality)");
    const safeCategory = escapeHtml(r.waste_category || "Unclassified");
    const safePriority = escapeHtml(r.priority || "Not assigned");
    const safeTrackingCode = escapeHtml(r.tracking_code || "N/A");
    const rawTrackCode = r.tracking_code || ((r.report_id !== undefined && r.report_id !== null) ? ("HBL-" + r.report_id) : "HBL-0");
    const safeTrackParam = escapeHtml(encodeURIComponent(rawTrackCode));
    const locMeta = findLocalityMeta(r.area);
    const wardLine = locMeta
        ? `<b>Ward Status:</b> ${renderLocalityWardBadge(locMeta)}${locMeta.boundary_warning ? " <span style=\"color:#b45309;\">(Boundary Margin)</span>" : ""}<br>`
        : `<b>Ward Status:</b> Unverified / Provisional<br>`;

    marker.bindPopup(`
        <div style="font-family: sans-serif; font-size: 12px; line-height: 1.45; min-width: 200px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                <strong style="color: ${priColor}; font-size: 13px;">🚨 Report #${safeReportId}</strong>
                <span class="badge" style="background: ${statusBadgeColor}; color: #ffffff; font-size: 10px;">${safeStatus}</span>
            </div>
            <b>Location:</b> ${safeLocation} (${safeArea})<br>
            ${wardLine}
            <b>Category:</b> ${safeCategory} | <b>Priority:</b> <span style="color: ${priColor}; font-weight: 700;">${safePriority}</span><br>
            <small style="color: #64748b; display: block; margin-top: 4px;">Tracking Code: <b>${safeTrackingCode}</b></small>
            <div style="margin-top: 6px; padding-top: 6px; border-top: 1px solid #e2e8f0;">
                <a href="/track?code=${safeTrackParam}" class="btn btn-outline btn-sm" style="font-size: 10px; padding: 3px 8px; text-decoration: none;">Track Status →</a>
            </div>
        </div>
    `);

    return marker;
}

// Helper: Render Native Leaflet Centroid Cluster for Multiple Complaints at Same Point
function renderClusterMarker(group, lat, lng) {
    const totalCount = group.length;
    const activeReports = group.filter(r => r.status !== "Resolved");
    const activeCount = activeReports.length;
    const hasUrgent = activeReports.some(r => r.priority === "Urgent");

    let badgeClass = "active";
    if (hasUrgent) badgeClass = "urgent";
    else if (activeCount === 0) badgeClass = "resolved";

    const clusterIcon = L.divIcon({
        className: "hubli-custom-cluster",
        html: `<div class="hubli-cluster-badge ${badgeClass}" title="${totalCount} complaints in this locality group">
                 <span>${totalCount}</span>
               </div>`,
        iconSize: [32, 32],
        iconAnchor: [16, 16]
    });

    const marker = L.marker([lat, lng], { icon: clusterIcon });

    // Cluster click interaction: open popup and zoom toward cluster location/bounds
    marker.on("click", function() {
        if (hdmcMap) {
            const currentZoom = hdmcMap.getZoom();
            const maxZoom = (typeof hdmcMap.getMaxZoom === "function" ? hdmcMap.getMaxZoom() : 18) || 18;
            const targetZoom = Math.min(currentZoom + 2, maxZoom);
            hdmcMap.setView([lat, lng], targetZoom, { animate: true });
        }
    });

    // Build scrollable inspection list for cluster popup
    let reportsHtml = "";
    group.forEach(r => {
        const isRes = (r.status === "Resolved");
        const statusColor = isRes ? "#10b981" : (r.status === "In Progress" ? "#f97316" : (r.status === "Cleaning Assigned" ? "#6366f1" : (r.status === "Under Review" ? "#f59e0b" : "#dc2626")));
        const safeRId = (r.report_id !== undefined && r.report_id !== null) ? escapeHtml(r.report_id) : "N/A";
        const safeSt = escapeHtml(r.status || "Unknown");
        const safeLoc = escapeHtml(r.location || "Location not provided");
        const safeCat = escapeHtml(r.waste_category || "Unclassified");
        const safePri = escapeHtml(r.priority || "Not assigned");
        const safeTrk = escapeHtml(r.tracking_code || "N/A");
        const rawTrack = r.tracking_code || ((r.report_id !== undefined && r.report_id !== null) ? ("HBL-" + r.report_id) : "HBL-0");
        const safeParam = escapeHtml(encodeURIComponent(rawTrack));

        reportsHtml += `
            <div style="padding: 6px 0; border-bottom: 1px solid #f1f5f9; font-size: 11px;">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <b>#${safeRId} (${safeTrk})</b>
                    <span style="font-size: 9px; padding: 2px 5px; border-radius: 4px; background: ${statusColor}; color: white;">${safeSt}</span>
                </div>
                <span style="color: #475569;">${safeLoc}</span><br>
                <small style="color: #64748b;">${safeCat} · Priority: <b>${safePri}</b></small>
                <div style="margin-top: 2px;">
                    <a href="/track?code=${safeParam}" style="font-size: 10px; color: #0284c7; text-decoration: none;">Track Status →</a>
                </div>
            </div>
        `;
    });

    const firstLocality = group[0].area || group[0].location || "Hubballi Sector";
    const safeFirstLocality = escapeHtml(firstLocality);

    let clusterScore = 0;
    group.forEach(r => {
        const pw = (r.priority === "Urgent" ? 4.0 : (r.priority === "High" ? 2.5 : (r.priority === "Medium" ? 1.2 : 0.8)));
        const sw = (r.status === "Reported" ? 1.5 : (r.status === "Under Review" ? 1.2 : (r.status === "Cleaning Assigned" || r.status === "In Progress" ? 0.8 : 0.0)));
        clusterScore += (pw * sw);
    });
    const safeClusterScore = clusterScore.toFixed(2);

    marker.bindPopup(`
        <div style="font-family: sans-serif; font-size: 12px; line-height: 1.4; width: 230px;">
            <strong style="color: #0f172a; font-size: 13px;">📍 Hotspot Cluster (${totalCount} Reports)</strong><br>
            <span style="font-size: 11px; color: #475569;">Locality: <b>${safeFirstLocality}</b></span><br>
            <div style="margin: 3px 0 5px; font-size: 11px;">
                <span style="color: #ea580c; font-weight: 700;">Severity Score: ${safeClusterScore}</span><br>
                <span style="color: #dc2626; font-weight: 700;">${activeCount} Active</span> · 
                <span style="color: #059669; font-weight: 700;">${totalCount - activeCount} Resolved</span>
            </div>
            <div class="cluster-popup-scroll">
                ${reportsHtml}
            </div>
            <small style="display: block; margin-top: 6px; font-size: 10px; color: #64748b;">
                💡 <i>Provisional locality centroid grouping</i>
            </small>
        </div>
    `, { maxWidth: 260 });

    return marker;
}

// ------------------------------------------------------------------------------
// 2. Dijkstra Route Polyline Display on Leaflet
// ------------------------------------------------------------------------------
function renderDijkstraRoute(mapElementId = "routeMap", routeCoordinates = []) {
    const mapEl = document.getElementById(mapElementId);
    if (!mapEl || typeof L === "undefined") return;

    const map = L.map(mapElementId).setView([15.3533, 75.1384], 13);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: '&copy; OpenStreetMap | HDMC Dijkstra Optimization'
    }).addTo(map);

    if (routeCoordinates && routeCoordinates.length > 0) {
        const latLngs = routeCoordinates.map(p => [p.lat, p.lng]);
        
        // Draw polyline
        const polyline = L.polyline(latLngs, {
            color: "#059669",
            weight: 5,
            opacity: 0.85,
            dashArray: "1, 8"
        }).addTo(map);

        // Add markers at each waypoint
        routeCoordinates.forEach((pt, idx) => {
            const isStart = idx === 0;
            const safePtName = escapeHtml(pt.name || "Waypoint");
            L.circleMarker([pt.lat, pt.lng], {
                radius: isStart ? 10 : 7,
                fillColor: isStart ? "#047857" : "#10b981",
                color: "#ffffff",
                weight: 2,
                fillOpacity: 1
            }).addTo(map).bindPopup(`<b>Stop #${idx + 1}:</b> ${safePtName}`);
        });

        map.fitBounds(polyline.getBounds(), { padding: [40, 40] });
    }
}

// ------------------------------------------------------------------------------
// 3. Real-Time AI Suggestion on Complaint Form
// ------------------------------------------------------------------------------
let typingTimer = null;
function setupRealtimeAIPredictor() {
    const descInput = document.getElementById("complaintDescription");
    const aiCategoryBadge = document.getElementById("aiSuggestedCategory");
    const aiPriorityBadge = document.getElementById("aiSuggestedPriority");
    const aiConfidenceBar = document.getElementById("aiConfidenceBar");
    const categorySelect = document.getElementById("wasteCategorySelect");
    const prioritySelect = document.getElementById("prioritySelect");

    if (!descInput) return;

    descInput.addEventListener("input", () => {
        clearTimeout(typingTimer);
        const text = descInput.value.trim();
        if (text.length < 5) return;

        typingTimer = setTimeout(() => {
            fetch("/api/predict-waste", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": getPageCsrfToken()
                },
                body: JSON.stringify({ description: text })
            })
            .then(res => res.json())
            .then(data => {
                if (data.waste_category && data.waste_category !== "Unclassified") {
                    if (aiCategoryBadge) {
                        aiCategoryBadge.innerHTML = `✨ AI Suggestion: <b>${escapeHtml(data.waste_category)}</b> (${escapeHtml(data.category_confidence)}% conf.)`;
                        aiCategoryBadge.style.display = "inline-block";
                    }
                    if (aiPriorityBadge) {
                        aiPriorityBadge.innerHTML = `Urgency: <b>${escapeHtml(data.priority)}</b> (${escapeHtml(data.priority_confidence)}%)`;
                        aiPriorityBadge.style.display = "inline-block";
                    }
                    if (aiConfidenceBar) {
                        aiConfidenceBar.style.width = `${data.category_confidence}%`;
                    }
                    // Auto-select in form for user convenience
                    if (categorySelect && (!categorySelect.value || categorySelect.value === "Unclassified")) {
                        categorySelect.value = data.waste_category;
                    }
                    if (prioritySelect) {
                        prioritySelect.value = data.priority;
                    }
                }
            })
            .catch(err => console.error("AI prediction error:", err));
        }, 500); // 500ms debounce
    });
}

// ------------------------------------------------------------------------------
// 4. Client-Side Image Preview & MobileNetV2 Deep Learning Classification
// ------------------------------------------------------------------------------
function setupImagePreview(inputId = "garbageImageInput", previewImgId = "previewImage") {
    const input = document.getElementById(inputId);
    const img = document.getElementById(previewImgId);
    const feedbackBox = document.getElementById("imageAiFeedback");
    const statusEl = document.getElementById("imageAiStatus");
    const detailsEl = document.getElementById("imageAiDetails");
    const catBadge = document.getElementById("imageCategoryBadge");
    const confText = document.getElementById("imageConfidenceText");
    const probBars = document.getElementById("imageProbBars");
    const categorySelect = document.getElementById("wasteCategorySelect");

    if (!input) return;

    input.addEventListener("change", (e) => {
        const file = e.target.files[0];
        if (!file) {
            if (feedbackBox) feedbackBox.style.display = "none";
            return;
        }

        const maxUploadBytes = parseInt(input.getAttribute("data-max-bytes") || String(16 * 1024 * 1024), 10);
        if (file.size > maxUploadBytes) {
            input.setCustomValidity("Selected file exceeds the maximum 16 MB upload limit.");
            input.reportValidity();
            if (feedbackBox) feedbackBox.style.display = "block";
            if (img) img.style.display = "none";
            if (detailsEl) detailsEl.style.display = "none";
            if (statusEl) {
                statusEl.innerHTML = "⚠️ File exceeds the maximum 16 MB upload limit. Please select a smaller image.";
                statusEl.style.color = "#b91c1c";
            }
            return;
        }
        input.setCustomValidity("");

        // Display local thumbnail
        if (img) {
            const reader = new FileReader();
            reader.onload = (evt) => {
                img.src = evt.target.result;
                img.style.display = "block";
            };
            reader.readAsDataURL(file);
        }

        if (feedbackBox) feedbackBox.style.display = "block";
        if (statusEl) {
            statusEl.innerHTML = "🔄 Analyzing photograph with MobileNetV2 Deep Learning AI...";
            statusEl.style.color = "var(--slate-700)";
        }
        if (detailsEl) detailsEl.style.display = "none";

        // Asynchronously classify image with MobileNetV2 backend
        const formData = new FormData();
        formData.append("garbage_image", file);

        fetch("/api/classify-image", {
            method: "POST",
            headers: { "X-CSRF-Token": getPageCsrfToken() },
            body: formData
        })
        .then(async (res) => {
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
                throw new Error(data.message || data.error || `Upload rejected (HTTP ${res.status})`);
            }
            return data;
        })
        .then(data => {
            if (data.success && data.predicted_category) {
                if (statusEl) {
                    statusEl.innerHTML = "✅ MobileNetV2 Visual Recognition Complete";
                    statusEl.style.color = "#166534";
                }
                if (detailsEl) detailsEl.style.display = "block";
                if (catBadge) {
                    catBadge.innerText = data.predicted_category;
                    catBadge.className = "badge badge-success";
                }
                if (confText) {
                    confText.innerText = `(${data.confidence}% confidence)`;
                }
                if (probBars && data.probabilities) {
                    const items = Object.entries(data.probabilities)
                        .map(([k, v]) => `<b>${escapeHtml(k)}:</b> ${escapeHtml(v)}%`)
                        .join(" | ");
                    probBars.innerHTML = `<span style="color: var(--slate-500);">Class Probabilities:</span> ${items}`;
                }
                // Auto-select category if unclassified or not explicitly selected
                if (categorySelect && (!categorySelect.value || categorySelect.value === "Unclassified")) {
                    categorySelect.value = data.predicted_category;
                }
            } else {
                if (statusEl) {
                    statusEl.innerHTML = `⚠️ Image Note: ${escapeHtml(data.error || "Inference unavailable")}`;
                    statusEl.style.color = "#b45309";
                }
            }
        })
        .catch(err => {
            console.warn("MobileNetV2 image classification request error:", err);
            if (statusEl) {
                statusEl.innerHTML = "ℹ️ Offline/Fallback: Photo uploaded. You can manually set the category above.";
                statusEl.style.color = "var(--slate-600)";
            }
        });
    });
}

// ------------------------------------------------------------------------------
// 5. Phase 4: Waste Hotspot Intelligence & Multi-Criteria Decision Scoring
// ------------------------------------------------------------------------------
const PRIORITY_WEIGHTS = {
    "Urgent": 4.0,
    "High": 2.5,
    "Medium": 1.2,
    "Low": 0.8
};

const STATUS_WEIGHTS = {
    "Reported": 1.5,
    "Under Review": 1.2,
    "Cleaning Assigned": 0.8,
    "In Progress": 0.8,
    "Resolved": 0.0
};

const PRIORITY_ALIASES = {
    "urgent": "Urgent",
    "high": "High",
    "medium": "Medium",
    "low": "Low"
};

const STATUS_ALIASES = {
    "reported": "Reported",
    "under review": "Under Review",
    "under_review": "Under Review",
    "cleaning assigned": "Cleaning Assigned",
    "cleaning_assigned": "Cleaning Assigned",
    "in progress": "In Progress",
    "in_progress": "In Progress",
    "resolved": "Resolved"
};

const DHARWAD_NAME_PATTERN = /\b(dharwad|malmaddi|saptapur|jubilee circle|sattur|kelgeri|sadhankeri|navalur|karnatak university|uas dharwad|vidyagiri)\b/i;
const DHARWAD_PIN_PATTERN = /\b5800(?:0[1-9]|1[01])\b/;

function isDharwadReport(r) {
    if (!r || typeof r !== "object") return true;
    const fields = [r.area, r.location, r.locality];
    for (const f of fields) {
        if (typeof f === "string" && (DHARWAD_NAME_PATTERN.test(f) || DHARWAD_PIN_PATTERN.test(f))) {
            return true;
        }
    }
    if (r.latitude !== undefined && r.latitude !== null && r.longitude !== undefined && r.longitude !== null) {
        const lat = parseFloat(r.latitude);
        const lng = parseFloat(r.longitude);
        if (!isInsideHubballi(lat, lng)) return true;
    }
    return false;
}

function normalizeHotspotAreaName(r) {
    const rawArea = (r.area !== undefined && r.area !== null) ? String(r.area).trim() : "";
    const rawLoc = (r.location !== undefined && r.location !== null) ? String(r.location).trim() : "";
    const candidate = (rawArea || rawLoc || "Hubballi Sector").replace(/\s+/g, " ");
    const aliasKey = candidate.toLowerCase();
    const aliasMap = {
        "vidyanagar": "Vidya Nagar",
        "vidya nagar": "Vidya Nagar",
        "old hubli": "Old Hubballi",
        "old hubballi": "Old Hubballi",
        "kittur chennamma circle": "Chennamma Circle",
        "chennamma circle": "Chennamma Circle"
    };
    return aliasMap[aliasKey] || candidate;
}

function parseHotspotTimestampMs(rawTs) {
    if (!rawTs) return NaN;
    if (rawTs instanceof Date) return rawTs.getTime();
    const text = String(rawTs).trim();
    if (!text) return NaN;
    const sqlIso = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(text) ? `${text.replace(" ", "T")}Z` : text;
    return Date.parse(sqlIso);
}

function calculateHotspotScores(reports) {
    if (!reports || !Array.isArray(reports)) return [];

    const localityMap = {};

    reports.forEach(r => {
        if (!r || isDharwadReport(r)) return;

        const locName = normalizeHotspotAreaName(r);
        if (!localityMap[locName]) {
            localityMap[locName] = {
                name: locName,
                reports: [],
                activeCount: 0,
                resolvedCount: 0,
                score: 0.0,
                lat: 0,
                lng: 0,
                categories: {}
            };
        }

        const entry = localityMap[locName];
        entry.reports.push(r);

        const normStatusKey = typeof r.status === "string" ? r.status.trim().replace(/\s+/g, " ").toLowerCase() : "";
        const normStatus = STATUS_ALIASES[normStatusKey] || "Unknown";

        const latVal = parseFloat(r.latitude);
        const lngVal = parseFloat(r.longitude);
        if ((!entry.lat || !entry.lng) && isInsideHubballi(latVal, lngVal)) {
            entry.lat = latVal;
            entry.lng = lngVal;
        }

        if (normStatus === "Resolved") {
            entry.resolvedCount++;
            return;
        }
        if (normStatus === "Unknown") {
            return;
        }

        entry.activeCount++;
        const cat = r.waste_category || "Unclassified";
        entry.categories[cat] = (entry.categories[cat] || 0) + 1;

        // Time Decay Calculation (7-day half-life if created_at timestamp exists, otherwise 1.0 baseline)
        let timeDecay = 1.0;
        const parsedMs = parseHotspotTimestampMs(r.created_at);
        if (Number.isFinite(parsedMs)) {
            const daysOld = Math.max(0, (Date.now() - parsedMs) / (1000 * 60 * 60 * 24));
            timeDecay = Math.pow(2, -daysOld / 7.0);
        }

        const normPriKey = typeof r.priority === "string" ? r.priority.trim().replace(/\s+/g, " ").toLowerCase() : "";
        const normPri = PRIORITY_ALIASES[normPriKey] || "Medium";
        const priWeight = PRIORITY_WEIGHTS[normPri];
        const statusWeight = STATUS_WEIGHTS[normStatus];

        // Formula: S(L) = Sum [ Priority Weight * Status Weight * Time Decay ]
        entry.score += (priWeight * statusWeight * timeDecay);
    });

    const result = [];
    Object.values(localityMap).forEach(loc => {
        loc.score = Math.round(loc.score * 100) / 100;

        // Prototype classification thresholds
        if (loc.score >= 15.0) {
            loc.classification = "Critical";
            loc.badgeClass = "critical";
        } else if (loc.score >= 8.0) {
            loc.classification = "High";
            loc.badgeClass = "high";
        } else if (loc.score >= 3.0) {
            loc.classification = "Moderate";
            loc.badgeClass = "moderate";
        } else if (loc.score > 0.0) {
            loc.classification = "Low";
            loc.badgeClass = "low";
        } else {
            loc.classification = "Zero (Inactive)";
            loc.badgeClass = "resolved";
        }

        // Dominant category (deterministic tie-break)
        let topCat = "Unclassified";
        let maxN = 0;
        Object.entries(loc.categories).sort((a, b) => a[0].localeCompare(b[0])).forEach(([c, n]) => {
            if (n > maxN) {
                maxN = n;
                topCat = c;
            }
        });
        loc.dominantCategory = topCat;

        // Zero-score or zero-active localities excluded from active hotspots
        if (loc.score > 0 && loc.activeCount > 0) {
            result.push(loc);
        }
    });

    result.sort((a, b) =>
        (b.score - a.score)
        || (b.activeCount - a.activeCount)
        || a.name.toLowerCase().localeCompare(b.name.toLowerCase())
    );
    return result;
}

function renderHotspotIntelligence(reports) {
    const hotspots = calculateHotspotScores(reports);

    let criticalCount = 0;
    let highCount = 0;
    let moderateCount = 0;
    let lowCount = 0;

    hotspots.forEach(h => {
        if (h.classification === "Critical") criticalCount++;
        else if (h.classification === "High") highCount++;
        else if (h.classification === "Moderate") moderateCount++;
        else if (h.classification === "Low") lowCount++;
    });

    // Update Summary Chips
    const critEl = document.getElementById("criticalHotspotsCount");
    if (critEl) critEl.innerText = criticalCount;
    const highEl = document.getElementById("highHotspotsCount");
    if (highEl) highEl.innerText = highCount;
    const modEl = document.getElementById("moderateHotspotsCount");
    if (modEl) modEl.innerText = moderateCount;
    const lowEl = document.getElementById("lowHotspotsCount");
    if (lowEl) lowEl.innerText = lowCount;

    // Update Hotspot Ranking Table
    const tableBody = document.getElementById("hotspotRankingBody");
    if (tableBody) {
        if (hotspots.length === 0) {
            tableBody.innerHTML = `<tr><td colspan="7" style="text-align: center; color: var(--slate-400); padding: 18px;">No active accumulation hotspots detected. All recorded complaints in filtered set are currently resolved.</td></tr>`;
        } else {
            let rowsHtml = "";
            hotspots.forEach((h, idx) => {
                const safeName = escapeHtml(h.name);
                const safeCat = escapeHtml(h.dominantCategory);
                const safeClass = escapeHtml(h.classification);
                const safeBadge = escapeHtml(h.badgeClass);
                const hasCoords = isInsideHubballi(h.lat, h.lng);

                rowsHtml += `
                    <tr>
                        <td style="font-weight: 700; color: var(--slate-700);">#${idx + 1}</td>
                        <td>
                            <b>${safeName}</b>
                            <small style="display: block; color: var(--slate-400); font-size: 10px;">${h.reports.length} report(s) evaluated</small>
                        </td>
                        <td><span class="badge badge-${safeBadge}" style="font-size: 11px;">${safeClass}</span></td>
                        <td><b style="font-family: monospace; font-size: 13px;">${h.score.toFixed(2)}</b></td>
                        <td>
                            <span style="color: #dc2626; font-weight: 700;">${h.activeCount} active</span> · 
                            <span style="color: #059669;">${h.resolvedCount} closed</span>
                        </td>
                        <td><span class="badge badge-neutral">${safeCat}</span></td>
                        <td>
                            ${hasCoords ? `<button type="button" class="btn btn-outline btn-sm" style="font-size: 10px; padding: 3px 8px;" onclick="panToLocality(${h.lat}, ${h.lng}, '${safeName}')">Focus Map 📍</button>` : `<span style="font-size: 10px; color: var(--slate-400);">Coords N/A</span>`}
                        </td>
                    </tr>
                `;
            });
            tableBody.innerHTML = rowsHtml;
        }
    }

    // Update Decision Support Cleanup Prioritization List
    const cleanupList = document.getElementById("cleanupPrioritizationList");
    if (cleanupList) {
        if (hotspots.length === 0) {
            cleanupList.innerHTML = `<div style="text-align: center; color: var(--slate-400); padding: 14px;">No immediate cleanup interventions recommended.</div>`;
        } else {
            let listHtml = "";
            hotspots.slice(0, 4).forEach((h, idx) => {
                const safeName = escapeHtml(h.name);
                const safeClass = escapeHtml(h.classification);
                const borderClass = `${h.badgeClass}-border`;
                listHtml += `
                    <div class="cleanup-card ${borderClass}" style="margin-bottom: 8px;">
                        <div>
                            <div style="display: flex; align-items: center; gap: 8px;">
                                <b style="font-size: 13px; color: var(--slate-900);">${idx + 1}. ${safeName}</b>
                                <span class="badge badge-${h.badgeClass}" style="font-size: 10px;">${safeClass}</span>
                            </div>
                            <small style="color: var(--slate-500); font-size: 11px;">
                                Severity Score: <b>${h.score.toFixed(2)}</b> · <b>${h.activeCount}</b> pending dispatch(es) · Primary waste: ${escapeHtml(h.dominantCategory)}
                            </small>
                        </div>
                        <span style="font-size: 11px; font-weight: 700; color: #0284c7; background: #f0f9ff; padding: 4px 8px; border-radius: 6px;">Advisory Rank #${idx + 1}</span>
                    </div>
                `;
            });
            cleanupList.innerHTML = listHtml;
        }
    }

    // Dynamic KPI summary updates
    let urgentHighActive = 0;
    let resolvedActive = 0;
    if (reports && Array.isArray(reports)) {
        reports.forEach(r => {
            if (r.status !== "Resolved" && (r.priority === "Urgent" || r.priority === "High")) {
                urgentHighActive++;
            }
            if (r.status === "Resolved") {
                resolvedActive++;
            }
        });
    }
    const uhEl = document.getElementById("urgentHighComplaintsCount");
    if (uhEl) uhEl.innerText = urgentHighActive;
    const resEl = document.getElementById("resolvedComplaintsCount");
    if (resEl) resEl.innerText = resolvedActive;
}

function panToLocality(lat, lng, localityName) {
    if (hdmcMap && !isNaN(lat) && !isNaN(lng) && lat !== 0 && lng !== 0) {
        hdmcMap.setView([lat, lng], 15, { animate: true });
        const mapContainer = document.getElementById("hubliMap");
        if (mapContainer) {
            mapContainer.scrollIntoView({ behavior: "smooth", block: "center" });
        }
    }
}
window.panToLocality = panToLocality;

// ------------------------------------------------------------------------------
// 6. Phase 3: Chart.js Interactive Dashboards & Instance Registry
// ------------------------------------------------------------------------------
const adminCharts = {};

function destroyChart(canvasId) {
    if (adminCharts[canvasId]) {
        try {
            adminCharts[canvasId].destroy();
        } catch (e) {
            console.warn("Chart destroy warning:", canvasId, e);
        }
        delete adminCharts[canvasId];
    }
}

function initAdminCharts(statsData) {
    if (typeof Chart === "undefined" || !statsData) return;

    // Chart 1: Waste Categories Doughnut Chart
    if (statsData.categories) {
        renderWasteCategoryChart(statsData.categories);
    }
}

function renderWasteCategoryChart(categoriesDict) {
    const canvas = document.getElementById("wasteCategoryChart");
    if (!canvas || typeof Chart === "undefined") return;

    destroyChart("wasteCategoryChart");

    const labels = Object.keys(categoriesDict || {});
    const dataVals = Object.values(categoriesDict || {});

    if (labels.length === 0) {
        labels.push("No reports logged");
        dataVals.push(1);
    }

    adminCharts["wasteCategoryChart"] = new Chart(canvas, {
        type: "doughnut",
        data: {
            labels: labels,
            datasets: [{
                data: dataVals,
                backgroundColor: ["#10b981", "#0284c7", "#f59e0b", "#ef4444", "#8b5cf6", "#64748b"]
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { position: "bottom" },
                title: { display: false }
            }
        }
    });
}

function renderStatusDistributionChart(statusDict) {
    const canvas = document.getElementById("statusDistributionChart");
    if (!canvas || typeof Chart === "undefined") return;

    destroyChart("statusDistributionChart");

    const statusColors = {
        "Reported": "#dc2626",
        "Under Review": "#f59e0b",
        "Cleaning Assigned": "#6366f1",
        "In Progress": "#f97316",
        "Resolved": "#10b981"
    };

    const labels = Object.keys(statusDict || {});
    const dataVals = Object.values(statusDict || {});
    const colors = labels.map(l => statusColors[l] || "#64748b");

    adminCharts["statusDistributionChart"] = new Chart(canvas, {
        type: "bar",
        data: {
            labels: labels,
            datasets: [{
                label: "Complaints",
                data: dataVals,
                backgroundColor: colors,
                borderRadius: 6
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false }
            },
            scales: {
                y: { beginAtZero: true, ticks: { precision: 0 } }
            }
        }
    });
}

function renderPriorityDistributionChart(priorityDict) {
    const canvas = document.getElementById("priorityDistributionChart");
    if (!canvas || typeof Chart === "undefined") return;

    destroyChart("priorityDistributionChart");

    const priColors = {
        "Urgent": "#dc2626",
        "High": "#ea580c",
        "Medium": "#0284c7",
        "Low": "#64748b"
    };

    const labels = Object.keys(priorityDict || {});
    const dataVals = Object.values(priorityDict || {});
    const colors = labels.map(l => priColors[l] || "#0284c7");

    adminCharts["priorityDistributionChart"] = new Chart(canvas, {
        type: "doughnut",
        data: {
            labels: labels,
            datasets: [{
                data: dataVals,
                backgroundColor: colors
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { position: "bottom" }
            }
        }
    });
}

function renderLocalityComparisonChart(localityDict) {
    const canvas = document.getElementById("localityComparisonChart");
    if (!canvas || typeof Chart === "undefined") return;

    destroyChart("localityComparisonChart");

    // Take top 7 localities
    const sorted = Object.entries(localityDict || {})
        .sort((a, b) => b[1] - a[1])
        .slice(0, 7);

    const labels = sorted.map(s => s[0]);
    const dataVals = sorted.map(s => s[1]);

    adminCharts["localityComparisonChart"] = new Chart(canvas, {
        type: "bar",
        data: {
            labels: labels,
            datasets: [{
                label: "Reports",
                data: dataVals,
                backgroundColor: "#059669",
                borderRadius: 6
            }]
        },
        options: {
            indexAxis: "y",
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false }
            },
            scales: {
                x: { beginAtZero: true, ticks: { precision: 0 } }
            }
        }
    });
}

function renderReportTrendChart(trendDict) {
    const canvas = document.getElementById("reportTrendChart");
    if (!canvas || typeof Chart === "undefined") return;

    destroyChart("reportTrendChart");

    const labels = Object.keys(trendDict || {});
    const dataVals = Object.values(trendDict || {});

    adminCharts["reportTrendChart"] = new Chart(canvas, {
        type: "line",
        data: {
            labels: labels,
            datasets: [{
                label: "Recorded Intake",
                data: dataVals,
                borderColor: "#0284c7",
                backgroundColor: "rgba(2, 132, 199, 0.15)",
                fill: true,
                tension: 0.3
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false }
            },
            scales: {
                y: { beginAtZero: true, ticks: { precision: 0 } }
            }
        }
    });
}

function updateDashboardCharts(reports) {
    if (!reports || !Array.isArray(reports) || typeof Chart === "undefined") return;

    const catDict = {};
    const statusDict = { "Reported": 0, "Under Review": 0, "Cleaning Assigned": 0, "In Progress": 0, "Resolved": 0 };
    const priDict = { "Urgent": 0, "High": 0, "Medium": 0, "Low": 0 };
    const locDict = {};
    const trendDict = {};

    reports.forEach(r => {
        const cat = r.waste_category || "Unclassified";
        catDict[cat] = (catDict[cat] || 0) + 1;

        if (statusDict[r.status] !== undefined) {
            statusDict[r.status]++;
        } else if (r.status) {
            statusDict[r.status] = 1;
        }

        if (priDict[r.priority] !== undefined) {
            priDict[r.priority]++;
        } else if (r.priority) {
            priDict[r.priority] = 1;
        }

        const loc = r.area || r.location || "Hubballi Sector";
        locDict[loc] = (locDict[loc] || 0) + 1;

        if (r.created_at) {
            const dt = new Date(r.created_at);
            if (!isNaN(dt.getTime())) {
                const monthKey = dt.toLocaleString("en-US", { month: "short", year: "2-digit" });
                trendDict[monthKey] = (trendDict[monthKey] || 0) + 1;
            }
        }
    });

    if (Object.keys(trendDict).length === 0) {
        trendDict["Current Intake Cycle"] = reports.length;
    }

    renderWasteCategoryChart(catDict);
    renderStatusDistributionChart(statusDict);
    renderPriorityDistributionChart(priDict);
    renderLocalityComparisonChart(locDict);
    renderReportTrendChart(trendDict);
}

function setupDescriptionValidation() {
    const textareas = document.querySelectorAll('textarea[data-min-meaningful-chars]');
    textareas.forEach((textarea) => {
        const minChars = parseInt(textarea.getAttribute("data-min-meaningful-chars") || "5", 10);
        const checkMeaningfulLength = () => {
            const trimmed = textarea.value.trim();
            const meaningful = trimmed.replace(/\s+/g, "");
            if (trimmed.length === 0) {
                textarea.setCustomValidity(`Description is required and must be at least ${minChars} meaningful characters.`);
                return false;
            }
            if (trimmed.length < minChars || meaningful.length < minChars) {
                textarea.setCustomValidity(`Please enter at least ${minChars} meaningful characters (spaces and tabs do not count).`);
                return false;
            }
            textarea.setCustomValidity("");
            return true;
        };

        textarea.addEventListener("input", checkMeaningfulLength);
        const form = textarea.closest("form");
        if (form) {
            form.addEventListener("submit", (event) => {
                if (!checkMeaningfulLength()) {
                    event.preventDefault();
                    textarea.reportValidity();
                }
            });
        }
    });
}

// Auto-initialize on DOM ready
document.addEventListener("DOMContentLoaded", () => {
    // Restore language preference
    const savedLang = localStorage.getItem("hdmc_lang") || "en";
    switchLanguage(savedLang);

    // Bind language selector
    const langSelect = document.getElementById("langSelector");
    if (langSelect) {
        langSelect.addEventListener("change", (e) => switchLanguage(e.target.value));
    }

    // Initialize map and live delta polling if element exists
    if (document.getElementById("hubliMap")) {
        initHubballiMap("hubliMap");
        pollLiveTelemetryUpdates(30000);
    }

    setupRealtimeAIPredictor();
    setupDescriptionValidation();
    setupFileSizeValidation();
    setupImagePreview();
});

function setupFileSizeValidation() {
    const fileInputs = document.querySelectorAll('input[type="file"][data-max-bytes]');
    fileInputs.forEach((fileInput) => {
        const maxBytes = parseInt(fileInput.getAttribute("data-max-bytes") || String(16 * 1024 * 1024), 10);
        const checkSize = () => {
            const f = fileInput.files && fileInput.files[0];
            if (f && f.size > maxBytes) {
                fileInput.setCustomValidity("Selected file exceeds the maximum 16 MB upload limit.");
                return false;
            }
            fileInput.setCustomValidity("");
            return true;
        };
        fileInput.addEventListener("change", checkSize);
        const form = fileInput.closest("form");
        if (form) {
            form.addEventListener("submit", (event) => {
                if (!checkSize()) {
                    event.preventDefault();
                    fileInput.reportValidity();
                }
            });
        }
    });
}


// P2-04 Task 3 & Task 5: Provenance-aware delta map polling and provisional ward helper
function findLocalityMeta(areaName) {
    if (!areaName || !cachedMapData || !Array.isArray(cachedMapData.localities)) return null;
    const target = String(areaName).trim().toLowerCase();
    return cachedMapData.localities.find((loc) => loc && String(loc.name || "").trim().toLowerCase() === target) || null;
}

function renderLocalityWardBadge(loc) {
    const wardText = loc && loc.ward_no !== null && loc.ward_no !== undefined ? `Ward ${loc.ward_no}` : "Ward Unassigned";
    const statusText = (loc && loc.ward_status) ? loc.ward_status : "Unverified / Provisional";
    return `${escapeHtml(wardText)} (${escapeHtml(statusText)})`;
}

let _mapTelemetryPollingInFlight = false;
function pollLiveTelemetryUpdates(intervalMs = 30000) {
    const mapEl = document.getElementById("hubliMap");
    if (!mapEl || typeof applyMapFilters !== "function") return null;
    return setInterval(() => {
        if (document.hidden || _mapTelemetryPollingInFlight) return;
        _mapTelemetryPollingInFlight = true;
        fetch("/api/map-data")
            .then((r) => (r.ok ? r.json() : null))
            .then((data) => {
                if (data) {
                    cachedMapData = data;
                    applyMapFilters();
                    if (typeof updateDashboardCharts === "function") {
                        updateDashboardCharts(cachedMapData.reports);
                    }
                }
            })
            .catch(() => {})
            .finally(() => {
                _mapTelemetryPollingInFlight = false;
            });
    }, intervalMs);
}
