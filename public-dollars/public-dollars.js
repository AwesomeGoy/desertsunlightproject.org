(function () {
  'use strict';
  var cache = {};
  var county = '';
  var FULL = null;
  var DATA = null;
  var byId = {};
  var kind = 'medicare';
  var map, layer, scope = 'focus';
  var sortKey = 'payment', sortDir = -1, shown = 50, filtered = [];
  var clusterBound = false;

  var FILES = {
    medicare: '/public-dollars/data/medicare.json',
    grants: '/public-dollars/data/grants.json'
  };

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function money(v, d) {
    if (v == null || isNaN(v)) return '—';
    var n = Number(v);
    var sign = n < 0 ? '-' : '';
    return sign + '$' + Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 });
  }
  function moneyShort(v) {
    if (v == null || isNaN(v)) return '—';
    var n = Number(v);
    var abs = Math.abs(n);
    var sign = n < 0 ? '-' : '';
    if (abs >= 1e9) return sign + '$' + (abs / 1e9).toLocaleString('en-US', { maximumFractionDigits: 1 }) + ' billion';
    if (abs >= 1e6) return sign + '$' + (abs / 1e6).toLocaleString('en-US', { maximumFractionDigits: 1 }) + ' million';
    return money(n);
  }
  function int(v) { return v == null || isNaN(v) ? '—' : Number(v).toLocaleString('en-US'); }
  function dec(v, d) { return v == null || isNaN(v) ? '—' : Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }); }
  function phone(p) { return p && String(p).length === 10 ? '(' + p.slice(0, 3) + ') ' + p.slice(3, 6) + '-' + p.slice(6) : (p || '—'); }
  var REL = { same_org: 'Same organisation', same_chain: 'Same chain', same_mailing_address: 'Different names, shared mailing address', distinct_orgs: 'Distinct organisation names' };

  function isGrants() { return kind === 'grants'; }
  function rowId(s) { return s.id || s.npi; }

  function color(s) {
    var v = s.dollars_per_sqft;
    if (v == null) return '#8a8a8a';
    if (isGrants()) {
      if (v < 100) return '#f4ecd9';
      if (v < 1000) return '#e8c27a';
      if (v < 10000) return '#d98b3a';
      if (v < 100000) return '#b4501c';
      return '#6e1a0c';
    }
    if (v < 5) return '#f4ecd9';
    if (v < 20) return '#e8c27a';
    if (v < 60) return '#d98b3a';
    if (v < 150) return '#b4501c';
    return '#6e1a0c';
  }
  function radius(s) {
    var v = s.dollars_per_sqft;
    if (v == null) return 4;
    if (isGrants()) return Math.max(4, Math.min(16, 4 + Math.log10(Math.max(v, 1)) * 2.2));
    return Math.max(4, Math.min(16, 4 + Math.sqrt(v) * 0.9));
  }
  function sqftText(s) {
    if (s.sqft == null) return 'No footprint match';
    return int(Math.round(s.sqft)) + (s.building_match === 'nearest_5m' ? ' (nearest within 5 m)' : '');
  }
  function oigText(s) { return s.oig_excluded ? 'Listed on HHS-OIG LEIE' : 'No LEIE match'; }

  function itemList(s) {
    if (isGrants()) {
      if (!s.top_items || !s.top_items.length) return '<p class="note">No award description published.</p>';
      return '<ol class="items">' + s.top_items.map(function (h) {
        return '<li>' + esc(h.text) + ' <span class="sub">' + money(h.amount) + '</span></li>';
      }).join('') + '</ol>';
    }
    if (!s.top_hcpcs || !s.top_hcpcs.length) return '<p class="note">No service-level rows published (suppressed or unavailable).</p>';
    return '<ol class="items">' + s.top_hcpcs.map(function (h) {
      return '<li><strong>' + esc(h.code) + '</strong> ' + esc(h.desc) + ' <span class="sub">est. ' + money(h.payment_est) + '</span></li>';
    }).join('') + '</ol>';
  }

  function renderLegend() {
    var rows = isGrants() ? [
      ['#f4ecd9', 'Under $100 / sq ft'],
      ['#e8c27a', '$100 – $1,000'],
      ['#d98b3a', '$1,000 – $10,000'],
      ['#b4501c', '$10,000 – $100,000'],
      ['#6e1a0c', '$100,000 and up']
    ] : [
      ['#f4ecd9', 'Under $5 / sq ft'],
      ['#e8c27a', '$5 – $20'],
      ['#d98b3a', '$20 – $60'],
      ['#b4501c', '$60 – $150'],
      ['#6e1a0c', '$150 and up']
    ];
    document.getElementById('legend').innerHTML = rows.map(function (r) {
      return '<li><span class="sw" style="background:' + r[0] + '"></span>' + esc(r[1]) + '</li>';
    }).join('') + '<li><span class="sw grey"></span>No building match</li>';
  }

  function renderCopy() {
    var caveat = document.getElementById('caveat-body');
    if (isGrants()) {
      caveat.innerHTML = '<p>Every figure in this dataset comes from public federal or open datasets: USASpending.gov assistance awards, the ArcGIS World Geocoding Service, Microsoft US Building Footprints, and USGS aerial imagery.</p>' +
        '<p><strong>A high dollars-per-square-foot ratio is a mathematical comparison, not an accusation of fraud or wrongdoing.</strong> Federal assistance awards are often recorded at a headquarters or agency office and then passed through to other organisations, localities, or beneficiaries across Arizona. Award Amount is the award total reported by USASpending, which can span more than one fiscal year. Building footprints trace the whole roof outline, not the floor space a single tenant uses, and a listed suite can sit inside a multi-tenant building. Nothing here establishes that any recipient did anything improper.</p>';
      document.getElementById('map-intro').textContent = 'Each circle is one recipient at one listed street address. Circle colour and size follow USASpending award dollars per square foot of matched building footprint. Grey circles have no matched footprint. Use the layer switcher at the top right of the map to change between satellite and street views.';
      document.getElementById('outliers-intro').textContent = 'The first cards (up to 15) are the highest dollars-per-square-foot among building-matched recipients with at least $50,000 in reported award amounts. The last cards are the largest recipients by total award amount that were not already listed. Aerial images are USGS National Map imagery centred on each recipient’s geocoded address (red ring).';
      document.getElementById('clusters-intro').textContent = 'A shared-address cluster is a normalised street address listed by two or more recipient records. A shared-UEI cluster is one Unique Entity ID listed at two or more street addresses. With a county selected, a cluster appears if any member is in that county. State agencies, cities and related organisations often share a building or use more than one address, so a shared address is common and is not evidence of anything improper.';
      document.getElementById('map-scope-wrap').hidden = true;
      document.getElementById('tbl-scope-wrap').hidden = true;
      document.getElementById('oig-filter-wrap').hidden = true;
      document.getElementById('f-min-label').textContent = 'Minimum award amount ($)';
      document.getElementById('table-caption').textContent = areaName() + ' federal assistance award recipients, FY2024–FY2025';
    } else {
      caveat.innerHTML = '<p>Every figure in this dataset comes from public federal or open datasets: CMS Medicare billing files, the NPPES provider registry, the HHS-OIG exclusion list, the U.S. Census geocoder, Microsoft US Building Footprints, and USGS aerial imagery.</p>' +
        '<p><strong>A high dollars-per-square-foot ratio is a mathematical comparison, not an accusation of fraud or wrongdoing.</strong> Legitimate explanations include a supplier occupying one suite inside a multi-tenant building, a corporate or billing headquarters, mail-order or specialty-pharmacy fulfillment shipped from elsewhere, and chain locations. Building footprints trace the whole roof outline, not the floor space a single tenant uses, and a footprint can be out of date. Nothing here establishes that any supplier did anything improper.</p>';
      document.getElementById('map-intro').textContent = 'Each circle is one supplier NPI at its geocoded practice address. Circle colour and size follow 2024 Medicare dollars per square foot of matched building footprint. Grey circles have no matched footprint. Use the layer switcher at the top right of the map to change between satellite and street views.';
      document.getElementById('outliers-intro').textContent = 'The first cards (up to 15) are the highest dollars-per-square-foot among building-matched physical DME, medical supply, orthotic, prosthetic, home-health and clinic suppliers with at least $50,000 in 2024 Medicare payments. The last cards are the largest suppliers by total 2024 Medicare payments that were not already listed. Aerial images are USGS National Map imagery centred on each supplier’s geocoded address (red ring).';
      document.getElementById('clusters-intro').textContent = 'A cluster is a phone number, fax number or street address listed by two or more distinct Arizona supplier NPIs in the NPPES registry (phones and faxes) or the CMS address file (street addresses). With a county selected, a cluster appears if any member is in that county. Multi-location practices and chains routinely share a central phone or fax, so a shared contact is common and is not evidence of anything improper.';
      document.getElementById('map-scope-wrap').hidden = false;
      document.getElementById('tbl-scope-wrap').hidden = false;
      document.getElementById('oig-filter-wrap').hidden = false;
      document.getElementById('f-min-label').textContent = 'Minimum 2024 Medicare payment ($)';
      document.getElementById('map-scope-all').textContent = 'All ' + int(DATA.suppliers.length) + ' suppliers';
      document.getElementById('tbl-scope-all').textContent = 'All ' + int(DATA.suppliers.length) + ' suppliers';
      document.getElementById('table-caption').textContent = areaName() + ' Medicare DMEPOS suppliers, 2024';
    }
    renderSources();
    renderLegend();
  }

  function coverage() {
    var m = FULL.summary;
    var total = FULL.suppliers.length;
    return int(m.mapped) + ' of ' + int(total) + ' records statewide have a map point (' + int(m.mapped_approximate) + ' approximate); ' +
      int(m.building_matched) + ' are matched to a building footprint and ' + int(m.building_unmatched) + ' are not. ' +
      int(m.county_unknown) + ' could not be assigned to a county and appear only under All Arizona. Aerial images are stored for outlier cards only. No assessor or parcel lookup is used for any county.';
  }

  function renderSources() {
    var el = document.getElementById('sources-body');
    if (isGrants()) {
      el.innerHTML = '<ol class="sources">' +
        '<li><strong>USASpending.gov, federal assistance awards.</strong> Recipient name, UEI, listed recipient address, awarding agency, award type, description and Award Amount. Search window: federal fiscal years 2024 and 2025 (1 October 2023 through 30 September 2025). Award types: block grant, formula grant, project grant and cooperative agreement. Recipient location filtered to Arizona; county is the county USASpending returns for that filter. <a href="https://www.usaspending.gov/">usaspending.gov</a> · <a href="https://api.usaspending.gov/api/v2/search/spending_by_award/">award search API</a></li>' +
        '<li><strong>Arizona OpenBooks and AHCCCS.</strong> Checked first for a direct bulk file with both recipient street addresses and dollar amounts. OpenBooks did not expose a clean bulk street-address file for this comparison, and AHCCCS does not publish a bulk provider-payment file with street addresses, so this dataset uses USASpending instead.</li>' +
        '<li><strong>ArcGIS World Geocoding Service.</strong> Coordinates for each listed address. Some addresses (mostly PO boxes) resolve only to a ZIP code or street; those points are labelled approximate and are never matched to a building. <a href="https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer">geocode.arcgis.com</a></li>' +
        '<li><strong>Microsoft US Building Footprints.</strong> Building outlines. A recipient is matched to the footprint containing its geocoded point, otherwise to the nearest footprint within 5 metres. Area is computed in EPSG:26912 and converted to square feet. <a href="https://github.com/microsoft/USBuildingFootprints">github.com/microsoft/USBuildingFootprints</a></li>' +
        '<li><strong>USGS National Map imagery.</strong> Aerial thumbnails. <a href="https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer">basemap.nationalmap.gov — USGS Imagery Only</a></li>' +
        '<li><strong>Basemaps.</strong> Esri World Imagery and OpenStreetMap contributors.</li>' +
        '</ol><h3>Definitions</h3><ul>' +
        '<li><strong>Coverage</strong>: ' + coverage() + '</li>' +
        '<li><strong>Recipient address</strong> = one recipient UEI at one normalised street address. Suite, floor and spelling variants of the same street were grouped. ' + int(FULL.summary.excluded_awards) + ' awards totalling ' + money(FULL.summary.excluded_amount) + ' were listed as redacted or masked for privacy and have no street address, so they are excluded from the map, the ratios and the recipient count.</li>' +
        '<li><strong>$ / sq ft</strong> = summed Award Amount for that recipient address ÷ footprint area of the matched building. Left blank when there is no footprint match or the summed amount is not positive.</li>' +
        '<li><strong>Shared street address</strong> groups recipient records whose normalised street and city match, including different UEIs at the same building.</li>' +
        '<li><strong>Shared UEI</strong> groups one Unique Entity ID that appears at more than one street address.</li>' +
        '</ul><h3>Data notes</h3><ul>' +
        '<li><strong>Approximate addresses and missing aerials</strong>: 157 grant recipient addresses (mostly PO boxes) resolve only to a ZIP code or street and are never matched to a building; 26 grant outlier cards have no aerial image for that reason.</li>' +
        '<li><strong>Small building footprints</strong>: A small single-building footprint at a headquarters or listed address can inflate dollars-per-square-foot ratios for multi-building, campus, tribal or county recipients (for example, Pascua Yaqui Tribe and Pinal County).</li>' +
        '<li><strong>No assessor or parcel lookups</strong>: County assessor and parcel records are not used for any county.</li>' +
        '</ul>';
    } else {
      el.innerHTML = '<ol class="sources">' +
        '<li><strong>CMS Medicare Durable Medical Equipment, Devices &amp; Supplies by Supplier, 2024.</strong> Supplier NPI, name, practice address, specialty, beneficiaries, claims and Medicare payment. <a href="https://data.cms.gov/provider-summary-by-type-of-service/medicare-durable-medical-equipment-devices-supplies/medicare-durable-medical-equipment-devices-supplies-by-supplier">data.cms.gov — DMEPOS by Supplier</a></li>' +
        '<li><strong>CMS Medicare DMEPOS by Supplier and Service, 2024.</strong> Top billed HCPCS codes. Line payments are estimated as average Medicare payment × services. CMS suppresses some service rows and beneficiary counts below 11. <a href="https://data.cms.gov/provider-summary-by-type-of-service/medicare-durable-medical-equipment-devices-supplies/medicare-durable-medical-equipment-devices-supplies-by-supplier-and-service">data.cms.gov — DMEPOS by Supplier and Service</a></li>' +
        '<li><strong>NPPES NPI Registry.</strong> Practice phone and fax, mailing address and NPI status, used for the shared-contact clusters. <a href="https://npiregistry.cms.hhs.gov/">npiregistry.cms.hhs.gov</a></li>' +
        '<li><strong>HHS-OIG List of Excluded Individuals/Entities (LEIE).</strong> Matched by NPI, and by exact normalised name plus Arizona address state. <a href="https://oig.hhs.gov/exclusions/exclusions_list.asp">oig.hhs.gov — LEIE</a></li>' +
        '<li><strong>U.S. Census Bureau geocoder.</strong> County assignment, by address match, then by the county containing the geocoded point. <a href="https://geocoding.geo.census.gov/">geocoding.geo.census.gov</a></li>' +
        '<li><strong>ArcGIS World Geocoding Service.</strong> Coordinates for each practice address. <a href="https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer">geocode.arcgis.com</a></li>' +
        '<li><strong>Microsoft US Building Footprints.</strong> Building outlines. A supplier is matched to the footprint containing its rooftop point, otherwise to the nearest footprint within 5 metres. Area is computed in EPSG:26912 (NAD83 / UTM zone 12N) and converted to square feet. <a href="https://github.com/microsoft/USBuildingFootprints">github.com/microsoft/USBuildingFootprints</a></li>' +
        '<li><strong>USGS National Map imagery.</strong> Aerial thumbnails. <a href="https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer">basemap.nationalmap.gov — USGS Imagery Only</a></li>' +
        '<li><strong>Basemaps.</strong> Esri World Imagery and OpenStreetMap contributors.</li>' +
        '</ol><h3>Definitions</h3><ul>' +
        '<li><strong>Coverage</strong>: ' + coverage() + '</li>' +
        '<li><strong>$ / sq ft</strong> = 2024 Medicare payment to the supplier ÷ footprint area of the matched building.</li>' +
        '<li><strong>$ / beneficiary</strong> and <strong>claims / beneficiary</strong> use the CMS supplier totals; blank where CMS suppressed the beneficiary count.</li>' +
        '<li><strong>Physical DME/supply focus</strong> = CMS specialties for medical supply companies, prosthetists, orthotists, home infusion therapy, clinic or group practices, and “All Other Suppliers”. Retail pharmacies, mass immunizers, centralized flu billers and individual physician or therapist offices appear only under “All suppliers”.</li>' +
        '<li><strong>Cluster relation</strong>: “same organisation” means every member has the same normalised name; “same chain” means a shared chain brand (for example CVS); “shared mailing address” means different names but one NPPES mailing address; “distinct organisations” means none of those apply.</li>' +
        '</ul><h3>Data notes</h3><ul>' +
        '<li><strong>Approximate addresses and county coverage</strong>: 1 supplier resolves only to a ZIP code or street and is not matched to a building. Greenlee County has no listed 2024 Medicare DMEPOS suppliers.</li>' +
        '<li><strong>No assessor or parcel lookups</strong>: County assessor and parcel records are not used for any county.</li>' +
        '</ul>';
    }
  }

  function renderKpis() {
    var m = DATA.summary;
    var items;
    if (isGrants()) {
      items = [
        ['Recipient addresses', int(m.recipients), int(m.award_rows) + ' assistance awards in the FY2024–FY2025 window'],
        ['Award amounts', moneyShort(m.payment), money(m.payment) + ' summed Award Amount'],
        ['Building-matched', int(m.building_matched), m.building_within + ' inside a footprint, ' + m.building_nearest_5m + ' within 5 m; ' + m.building_unmatched + ' unmatched'],
        ['Shared street addresses', int(m.shared_address_clusters), m.shared_address_clusters_distinct_orgs + ' with distinct organisation names'],
        ['Shared UEI, multiple addresses', int(m.shared_uei_clusters), 'one UEI listed at more than one street address'],
        ['Redacted awards excluded', int(m.excluded_awards), money(m.excluded_amount) + ' with no public street address']
      ];
      document.getElementById('overview-note').textContent = 'Award Amount is the award total reported by USASpending for assistance awards returned for recipient locations in ' + areaName() + ' in FY2024–FY2025. It is not a count of dollars spent inside the listed building.';
    } else {
      items = [
        [county ? 'County suppliers' : 'Arizona suppliers', int(m.suppliers), county ? 'of ' + int(m.az_suppliers) + ' Arizona DMEPOS suppliers' : 'in all 15 counties’ CMS file'],
        ['2024 Medicare payments', money(m.payment), county ? 'Arizona total ' + money(m.az_payment) : 'Statewide total'],
        ['Building-matched', int(m.building_matched), m.building_within + ' inside a footprint, ' + m.building_nearest_5m + ' within 5 m; ' + m.building_unmatched + ' unmatched'],
        ['HHS-OIG exclusion matches', int(m.oig_excluded), 'by NPI or exact name + Arizona'],
        ['Shared phone clusters', int(m.shared_phone_clusters), m.shared_phone_clusters_distinct_orgs + ' with distinct organisation names'],
        ['Shared fax clusters', int(m.shared_fax_clusters), m.shared_fax_clusters_distinct_orgs + ' with distinct organisation names'],
        ['Shared street address clusters', int(m.shared_address_clusters), m.shared_building_street_clusters + ' when suites in the same building are grouped'],
        ['Physical DME/supply focus', int(m.focus_suppliers), money(m.focus_payment) + ' in 2024 payments']
      ];
      document.getElementById('overview-note').textContent = 'Beneficiary counts are suppressed by CMS for ' + m.beneficiaries_suppressed + ' suppliers in ' + areaName() + '; per-beneficiary ratios are left blank for those rows.';
    }
    document.getElementById('kpis').innerHTML = items.map(function (it) {
      return '<div><dt>' + esc(it[0]) + '</dt><dd>' + esc(it[1]) + '<small>' + esc(it[2]) + '</small></dd></div>';
    }).join('');
  }

  function placeNote(s) {
    var approx = s.lat != null && ['PointAddress', 'Subaddress', 'StreetAddress', 'POI'].indexOf(s.geocode_type) === -1;
    return '<div class="sub">' + esc(s.county ? DATA.counties[s.county] + ' County' : 'County not determined') +
      (approx ? ' · approximate map point (ZIP or street level)' : '') + '</div>';
  }

  function popupHtml(s) {
    var img = s.aerial ? '<img src="/' + esc(s.aerial) + '" width="600" height="400" alt="Aerial view centred on ' + esc(s.name) + ', ' + esc(s.address) + '" loading="lazy">' : '';
    if (isGrants()) {
      return '<h3>' + esc(s.name) + '</h3><div>' + esc(s.address) + ', ' + esc(s.city) + ', AZ ' + esc(s.zip) + '</div>' + placeNote(s) +
        '<div>' + esc(s.specialty) + (s.uei ? ' · UEI ' + esc(s.uei) : '') + '</div>' + img +
        '<dl><dt>Award amount</dt><dd>' + money(s.payment) + '</dd>' +
        '<dt>Awards</dt><dd>' + int(s.awards) + '</dd>' +
        '<dt>Building sq ft</dt><dd>' + esc(sqftText(s)) + '</dd>' +
        '<dt>$ / sq ft</dt><dd>' + dec(s.dollars_per_sqft, 2) + '</dd></dl>' +
        '<div><strong>Largest award descriptions</strong></div>' + itemList(s);
    }
    return '<h3>' + esc(s.name) + '</h3><div>' + esc(s.address) + ', ' + esc(s.city) + ', AZ ' + esc(s.zip) + '</div>' + placeNote(s) +
      '<div>' + esc(s.specialty) + ' · NPI ' + esc(s.npi) + '</div>' + img +
      '<dl><dt>2024 Medicare $</dt><dd>' + money(s.payment) + '</dd>' +
      '<dt>Beneficiaries</dt><dd>' + int(s.beneficiaries) + '</dd>' +
      '<dt>Building sq ft</dt><dd>' + esc(sqftText(s)) + '</dd>' +
      '<dt>$ / sq ft</dt><dd>' + dec(s.dollars_per_sqft, 2) + '</dd>' +
      '<dt>OIG</dt><dd>' + esc(oigText(s)) + '</dd></dl>' +
      '<div><strong>Top billed items</strong></div>' + itemList(s);
  }

  function drawMap() {
    if (!layer) return;
    layer.clearLayers();
    var n = 0;
    DATA.suppliers.forEach(function (s) {
      if (!isGrants() && scope === 'focus' && !s.is_facility_type) return;
      if (s.lat == null || s.lon == null) return;
      var c = L.circleMarker([s.lat, s.lon], {
        radius: radius(s), color: '#1d1812', weight: s.outlier ? 2.5 : 1, fillColor: color(s), fillOpacity: 0.85
      });
      c.bindPopup(function () { return popupHtml(s); }, { maxWidth: 340, minWidth: 240 });
      c.bindTooltip(s.name + ' — ' + money(s.payment) + (s.dollars_per_sqft != null ? ' · ' + dec(s.dollars_per_sqft, 1) + '/sq ft' : ''));
      c.addTo(layer);
      n++;
    });
    var noun = isGrants() ? 'recipient addresses' : 'suppliers';
    document.getElementById('map-status').textContent = n + ' ' + noun + ' plotted' + (!isGrants() && scope === 'focus' ? ' (physical DME/supply focus).' : '.') + ' Darker outlines mark the outlier cards below.';
    var pts = [];
    layer.eachLayer(function (ly) { if (ly.getLatLng) pts.push(ly.getLatLng()); });
    if (!map) return;
    // All Arizona opens on the state outline; a county opens on its own records.
    if (!county || !pts.length) map.fitBounds([[31.33, -114.82], [37.0, -109.04]]);
    else map.fitBounds(L.latLngBounds(pts).pad(0.1), { maxZoom: 13 });
  }

  function initMap() {
    if (map) { drawMap(); return; }
    map = L.map('map', { scrollWheelZoom: false, preferCanvas: true }).setView([34.2, -111.7], 6);
    var sat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
      maxZoom: 19, attribution: 'Imagery &copy; Esri, Maxar, Earthstar Geographics'
    });
    var streets = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    });
    sat.addTo(map);
    L.control.layers({ 'Satellite (Esri World Imagery)': sat, 'Street (OpenStreetMap)': streets }, null, { collapsed: false }).addTo(map);
    layer = L.layerGroup().addTo(map);
    document.querySelectorAll('input[name=map-scope]').forEach(function (r) {
      r.addEventListener('change', function () { scope = r.value; drawMap(); });
    });
    drawMap();
  }

  function renderCards() {
    var html = DATA.outliers.map(function (o) {
      var s = byId[o.npi];
      if (!s) return '';
      var tag = o.reason === 'top_dollars_per_sqft' ? 'Highest $ / sq ft · #' + o.rank : 'Largest total · #' + o.rank;
      var src = s.aerial ? '/' + s.aerial : '';
      var details;
      if (isGrants()) {
        details = '<dl><dt>Award amount</dt><dd>' + money(s.payment) + '</dd>' +
          '<dt>Awards</dt><dd>' + int(s.awards) + '</dd>' +
          '<dt>Main awarding agency</dt><dd>' + esc(s.specialty || '—') + '</dd>' +
          '<dt>Building footprint</dt><dd>' + esc(sqftText(s)) + '</dd>' +
          '<dt>$ / sq ft</dt><dd>' + dec(s.dollars_per_sqft, 2) + '</dd>' +
          '<dt>UEI</dt><dd>' + esc(s.uei || '—') + '</dd></dl>' +
          '<div><strong>Largest award descriptions</strong></div>' + itemList(s);
      } else {
        details = '<dl><dt>2024 Medicare payments</dt><dd>' + money(s.payment) + '</dd>' +
          '<dt>Beneficiaries</dt><dd>' + int(s.beneficiaries) + '</dd>' +
          '<dt>Claims</dt><dd>' + int(s.claims) + '</dd>' +
          '<dt>Claims / beneficiary</dt><dd>' + dec(s.claims_per_beneficiary, 2) + '</dd>' +
          '<dt>$ / beneficiary</dt><dd>' + money(s.dollars_per_beneficiary) + '</dd>' +
          '<dt>Building footprint</dt><dd>' + esc(sqftText(s)) + '</dd>' +
          '<dt>$ / sq ft</dt><dd>' + dec(s.dollars_per_sqft, 2) + '</dd>' +
          '<dt>HHS-OIG status</dt><dd>' + esc(oigText(s)) + '</dd></dl>' +
          '<div><strong>Top billed items</strong></div>' + itemList(s);
      }
      var ident = isGrants() ? (s.uei ? 'UEI ' + s.uei : '') : (esc(s.specialty) + ' · NPI ' + esc(s.npi));
      if (isGrants()) ident = esc(s.specialty) + (s.uei ? ' · UEI ' + esc(s.uei) : '');
      return '<article class="card">' +
        (src ? '<figure><img src="' + esc(src) + '" width="600" height="400" loading="lazy" alt="Aerial view centred on the listed address of ' + esc(s.name) + ' at ' + esc(s.address) + ', ' + esc(s.city) + '"><span class="ring" aria-hidden="true"></span><figcaption>USGS National Map imagery · red ring marks the geocoded address</figcaption></figure>' : '<p class="note">No aerial image: this address resolves only to a ZIP code or street.</p>') +
        '<div class="body"><div class="tag">' + esc(tag) + '</div>' +
        '<h3>' + esc(s.name) + '</h3>' +
        '<p class="addr">' + esc(s.address) + ', ' + esc(s.city) + ', AZ ' + esc(s.zip) + '<br>' + ident + '</p>' +
        details +
        (s.context ? '<p class="ctx">' + esc(s.context) + '</p>' : '') +
        '</div></article>';
    }).join('');
    document.getElementById('cards').innerHTML = html || '<p>No record in ' + esc(areaName()) + ' meets the outlier card rules.</p>';
  }

  function fillClusterSelect() {
    var sel = document.getElementById('cluster-kind');
    if (isGrants()) {
      sel.innerHTML = '<option value="address">Shared street address</option><option value="uei">Same UEI, different street addresses</option>';
    } else {
      sel.innerHTML = '<option value="phone">Shared phone</option><option value="fax">Shared fax</option><option value="address">Shared street address (same suite)</option><option value="building_street">Shared street address (same building, any suite)</option>';
    }
  }

  function renderClusters() {
    var kindSel = document.getElementById('cluster-kind').value;
    var distinctOnly = document.getElementById('cluster-distinct').checked;
    var source = (DATA.clusters && DATA.clusters[kindSel]) || [];
    var list = source.filter(function (c) { return !distinctOnly || c.relation === 'distinct_orgs'; });
    var label = { phone: 'Phone', fax: 'Fax', address: 'Address', building_street: 'Building street address', uei: 'UEI' }[kindSel] || 'Cluster';
    document.getElementById('cluster-status').textContent = list.length + ' cluster' + (list.length === 1 ? '' : 's') + ' shown.';
    var unit = isGrants() ? 'records' : 'NPIs';
    var dollars = isGrants() ? 'combined award amounts ' : 'combined 2024 Medicare payments ';
    document.getElementById('cluster-list').innerHTML = list.map(function (c) {
      var key = (kindSel === 'phone' || kindSel === 'fax') ? phone(c.key) : c.key;
      return '<article class="cluster"><h3>' + esc(label) + ' ' + esc(key) + ' <span class="pill">' + c.npi_count + ' ' + unit + '</span></h3>' +
        '<p class="meta">' + esc(REL[c.relation] || c.relation) + ' · ' + c.org_count + ' distinct name' + (c.org_count === 1 ? '' : 's') + ' · ' + dollars + money(c.total_payment) + '</p>' +
        '<ul>' + c.members.map(function (m) {
          var idbit = isGrants() ? (m.uei ? ' · UEI ' + esc(m.uei) : '') : ' · NPI ' + esc(m.npi);
          return '<li>' + esc(m.name) + ' — ' + esc(m.address) + ', ' + esc(m.city) + ' <span class="sub">' + esc(m.specialty || '') + ' · ' + money(m.payment) + idbit + '</span></li>';
        }).join('') + '</ul></article>';
    }).join('') || '<p>No clusters match this filter.</p>';
  }

  function renderHead() {
    var head = document.getElementById('table-head');
    if (isGrants()) {
      head.innerHTML = '<th scope="col"><button type="button" data-sort="name">Recipient</button></th>' +
        '<th scope="col"><button type="button" data-sort="city">City</button></th>' +
        '<th scope="col"><button type="button" data-sort="specialty">Awarding agency</button></th>' +
        '<th scope="col" class="num" aria-sort="descending"><button type="button" data-sort="payment">Award amount</button></th>' +
        '<th scope="col" class="num"><button type="button" data-sort="awards">Awards</button></th>' +
        '<th scope="col" class="num"><button type="button" data-sort="sqft">Building sq ft</button></th>' +
        '<th scope="col" class="num"><button type="button" data-sort="dollars_per_sqft">$ / sq ft</button></th>' +
        '<th scope="col"><button type="button" data-sort="uei">UEI</button></th>';
    } else {
      head.innerHTML = '<th scope="col"><button type="button" data-sort="name">Supplier</button></th>' +
        '<th scope="col"><button type="button" data-sort="city">City</button></th>' +
        '<th scope="col"><button type="button" data-sort="specialty">Specialty</button></th>' +
        '<th scope="col" class="num" aria-sort="descending"><button type="button" data-sort="payment">2024 Medicare $</button></th>' +
        '<th scope="col" class="num"><button type="button" data-sort="beneficiaries">Beneficiaries</button></th>' +
        '<th scope="col" class="num"><button type="button" data-sort="claims_per_beneficiary">Claims / bene</button></th>' +
        '<th scope="col" class="num"><button type="button" data-sort="sqft">Building sq ft</button></th>' +
        '<th scope="col" class="num"><button type="button" data-sort="dollars_per_sqft">$ / sq ft</button></th>' +
        '<th scope="col"><button type="button" data-sort="oig_excluded">OIG</button></th>';
    }
    head.querySelectorAll('button').forEach(function (b) {
      b.addEventListener('click', function () {
        var k = b.dataset.sort;
        if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = (k === 'name' || k === 'city' || k === 'specialty' || k === 'uei') ? 1 : -1; }
        applyFilters();
      });
    });
  }

  function applyFilters() {
    var scEl = document.querySelector('input[name=tbl-scope]:checked');
    var sc = scEl ? scEl.value : 'all';
    var q = document.getElementById('f-search').value.trim().toLowerCase();
    var city = document.getElementById('f-city').value;
    var oig = document.getElementById('f-oig').value;
    var min = parseFloat(document.getElementById('f-min').value);
    filtered = DATA.suppliers.filter(function (s) {
      if (!isGrants() && sc === 'focus' && !s.is_facility_type) return false;
      if (city && s.city !== city) return false;
      if (!isGrants() && oig === 'yes' && !s.oig_excluded) return false;
      if (!isGrants() && oig === 'no' && s.oig_excluded) return false;
      if (!isNaN(min) && (s.payment || 0) < min) return false;
      var hay = (s.name + ' ' + s.address + ' ' + s.city + ' ' + (s.zip || '') + ' ' + (s.npi || '') + ' ' + (s.id || '') + ' ' + (s.uei || '') + ' ' + (s.specialty || '')).toLowerCase();
      if (q && hay.indexOf(q) === -1) return false;
      return true;
    });
    filtered.sort(function (a, b) {
      var x = a[sortKey], y = b[sortKey];
      if (sortKey === 'oig_excluded') { x = x ? 1 : 0; y = y ? 1 : 0; }
      if (typeof x === 'string' || typeof y === 'string') {
        x = (x || '').toString().toLowerCase(); y = (y || '').toString().toLowerCase();
        return x < y ? -sortDir : x > y ? sortDir : 0;
      }
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      return (x - y) * sortDir;
    });
    renderTable();
  }

  function renderTable() {
    var tb = document.querySelector('#suppliers tbody');
    tb.innerHTML = filtered.slice(0, shown).map(function (s) {
      if (isGrants()) {
        return '<tr><td>' + esc(s.name) + '<span class="sub">' + esc(s.address) + '</span></td>' +
          '<td>' + esc(s.city) + '</td><td>' + esc(s.specialty) + '</td>' +
          '<td class="num">' + money(s.payment) + '</td>' +
          '<td class="num">' + int(s.awards) + '</td>' +
          '<td class="num">' + (s.sqft == null ? '—' : int(Math.round(s.sqft))) + '</td>' +
          '<td class="num">' + dec(s.dollars_per_sqft, 2) + '</td>' +
          '<td>' + esc(s.uei || '—') + '</td></tr>';
      }
      return '<tr><td>' + esc(s.name) + '<span class="sub">' + esc(s.address) + ' · NPI ' + esc(s.npi) + '</span></td>' +
        '<td>' + esc(s.city) + '</td><td>' + esc(s.specialty) + '</td>' +
        '<td class="num">' + money(s.payment) + '</td>' +
        '<td class="num">' + int(s.beneficiaries) + '</td>' +
        '<td class="num">' + dec(s.claims_per_beneficiary, 2) + '</td>' +
        '<td class="num">' + (s.sqft == null ? '—' : int(Math.round(s.sqft))) + '</td>' +
        '<td class="num">' + dec(s.dollars_per_sqft, 2) + '</td>' +
        '<td>' + (s.oig_excluded ? 'Listed' : 'No match') + '</td></tr>';
    }).join('');
    var total = filtered.reduce(function (a, s) { return a + (s.payment || 0); }, 0);
    var noun = isGrants() ? 'recipient addresses' : 'suppliers';
    var dlabel = isGrants() ? ' in award amounts.' : ' in 2024 Medicare payments.';
    document.getElementById('table-status').textContent = 'Showing ' + Math.min(shown, filtered.length) + ' of ' + filtered.length + ' matching ' + noun + ' · ' + money(total) + dlabel;
    document.getElementById('show-more').hidden = shown >= filtered.length;
    document.querySelectorAll('#suppliers thead th').forEach(function (th) {
      var b = th.querySelector('button');
      if (b && b.dataset.sort === sortKey) th.setAttribute('aria-sort', sortDir === 1 ? 'ascending' : 'descending');
      else th.removeAttribute('aria-sort');
    });
  }

  function fillCities() {
    var sel = document.getElementById('f-city');
    sel.innerHTML = '<option value="">All cities</option>';
    var cities = Array.from(new Set(DATA.suppliers.map(function (s) { return s.city; }).filter(Boolean))).sort();
    sel.insertAdjacentHTML('beforeend', cities.map(function (c) { return '<option>' + esc(c) + '</option>'; }).join(''));
  }

  function bindOnce() {
    if (clusterBound) return;
    clusterBound = true;
    document.getElementById('cluster-kind').addEventListener('change', renderClusters);
    document.getElementById('cluster-distinct').addEventListener('change', renderClusters);
    ['f-search', 'f-city', 'f-oig', 'f-min'].forEach(function (id) {
      document.getElementById(id).addEventListener('input', function () { shown = 50; applyFilters(); });
    });
    document.querySelectorAll('input[name=tbl-scope]').forEach(function (r) { r.addEventListener('change', function () { shown = 50; applyFilters(); }); });
    document.getElementById('show-more').addEventListener('click', function () { shown += 100; renderTable(); });
    document.querySelectorAll('.switcher button[data-dataset]').forEach(function (b) {
      b.addEventListener('click', function () { setDataset(b.getAttribute('data-dataset'), true); });
    });
  }

  // A link from the Search page (?q=...) fills the table search so the linked record is shown.
  function applyUrlQuery() {
    var q = new URLSearchParams(location.search).get('q');
    if (!q) return;
    document.getElementById('f-search').value = q;
    shown = 50;
  }

  function paint() {
    byId = {};
    DATA.suppliers.forEach(function (s) { byId[rowId(s)] = s; byId[s.npi] = s; });
    sortKey = 'payment'; sortDir = -1; shown = 50;
    document.getElementById('f-search').value = '';
    document.getElementById('f-min').value = '';
    applyUrlQuery();
    renderCopy();
    renderKpis();
    initMap();
    renderCards();
    fillClusterSelect();
    renderClusters();
    renderHead();
    fillCities();
    applyFilters();
    document.getElementById('dataset-status').textContent = isGrants()
      ? 'Showing federal assistance awards to recipients in ' + areaName() + ', FY2024–FY2025.'
      : 'Showing 2024 Medicare DMEPOS suppliers in ' + areaName() + '.';
    document.getElementById('overview-h').textContent = areaName() + ' at a glance';
    document.querySelectorAll('.switcher button[data-dataset]').forEach(function (b) {
      b.setAttribute('aria-pressed', String(b.getAttribute('data-dataset') === kind));
    });
    window.__publicDollarsReady = kind;
  }

  function load(which) {
    if (cache[which]) return Promise.resolve(cache[which]);
    return fetch(FILES[which]).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (d) { cache[which] = d; return d; });
  }

  function areaName() { return county ? DATA.counties[county] + ' County' : 'Arizona'; }

  function syncUrl() {
    if (!history.replaceState) return;
    var q = [];
    if (kind === 'grants') q.push('dataset=grants');
    if (county) q.push('county=' + county);
    history.replaceState(null, '', location.pathname + (q.length ? '?' + q.join('&') : '') + location.hash);
  }

  // The part of a statewide file that belongs to the chosen county, with its own totals.
  function view(full) {
    var rows = county ? full.suppliers.filter(function (s) { return s.county === county; }) : full.suppliers;
    var clusters = {};
    Object.keys(full.clusters).forEach(function (k) {
      clusters[k] = full.clusters[k].filter(function (c) { return !county || c.counties.indexOf(county) !== -1; });
    });
    var sum = function (list) { return Math.round(list.reduce(function (t, s) { return t + (s.payment || 0); }, 0) * 100) / 100; };
    var num = function (f) { return rows.filter(f).length; };
    var distinct = function (k) { return (clusters[k] || []).filter(function (c) { return c.relation === 'distinct_orgs'; }).length; };
    var all = full.summary;
    var m = {
      payment: sum(rows),
      building_within: num(function (s) { return s.building_match === 'within'; }),
      building_nearest_5m: num(function (s) { return s.building_match === 'nearest_5m'; }),
      building_unmatched: num(function (s) { return s.building_match === 'unmatched'; }),
      mapped: num(function (s) { return s.lat != null; }),
      shared_address_clusters: (clusters.address || []).length,
      shared_address_clusters_distinct_orgs: distinct('address')
    };
    m.building_matched = m.building_within + m.building_nearest_5m;
    if (full.id === 'usaspending-grants') {
      var ex = county ? (all.excluded_by_county[county] || [0, 0]) : [all.excluded_awards, all.excluded_amount];
      m.recipients = rows.length;
      m.award_rows = county ? (all.award_rows_by_county[county] || 0) : all.award_rows;
      m.excluded_awards = ex[0];
      m.excluded_amount = ex[1];
      m.shared_uei_clusters = (clusters.uei || []).length;
    } else {
      var focus = rows.filter(function (s) { return s.is_facility_type; });
      m.suppliers = rows.length;
      m.az_suppliers = all.az_suppliers;
      m.az_payment = all.az_payment;
      m.focus_suppliers = focus.length;
      m.focus_payment = sum(focus);
      m.oig_excluded = num(function (s) { return s.oig_excluded; });
      m.beneficiaries_suppressed = num(function (s) { return s.beneficiaries == null; });
      m.shared_phone_clusters = (clusters.phone || []).length;
      m.shared_phone_clusters_distinct_orgs = distinct('phone');
      m.shared_fax_clusters = (clusters.fax || []).length;
      m.shared_fax_clusters_distinct_orgs = distinct('fax');
      m.shared_building_street_clusters = (clusters.building_street || []).length;
    }
    return { id: full.id, counties: full.counties, suppliers: rows, clusters: clusters,
      outliers: full.outliers[county || 'all'] || [], summary: m };
  }

  function fillCounties(full) {
    var sel = document.getElementById('f-county');
    var n = {};
    full.suppliers.forEach(function (s) { n[s.county] = (n[s.county] || 0) + 1; });
    sel.innerHTML = '<option value="">All Arizona (' + int(full.suppliers.length) + ')</option>' +
      Object.keys(full.counties).sort().map(function (c) {
        return '<option value="' + c + '">' + esc(full.counties[c]) + ' (' + int(n[c] || 0) + ')</option>';
      }).join('');
    sel.value = county;
  }

  function setDataset(which, push) {
    if (which !== 'grants') which = 'medicare';
    kind = which;
    window.__publicDollarsReady = false;
    load(which).then(function (d) {
      if (county && !d.counties[county]) county = '';
      fillCounties(d);
      FULL = d;
      DATA = view(d);
      paint();
      if (push) syncUrl();
    }).catch(function (e) {
      document.getElementById('kpis').innerHTML = '<div><dt>Data failed to load</dt><dd>' + esc(e.message) + '</dd></div>';
      console.error(e);
    });
  }

  function start() {
    bindOnce();
    var params = new URLSearchParams(location.search);
    county = params.get('county') || '';
    document.getElementById('f-county').addEventListener('change', function (e) {
      county = e.target.value;
      setDataset(kind, true);
    });
    var initial = params.get('dataset') === 'grants' || location.hash === '#grants' ? 'grants' : 'medicare';
    setDataset(initial, false);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
