import {comparison, pointTitle} from "./revue.js";
import {loadOverview, review, searchSources} from "./dashboard.js";

const $ = id => document.getElementById(id);
const fmt = n => Number(n || 0).toLocaleString("fr-FR");

const esc = value => String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

const safeUrl = value => {
    try {
        const u = new URL(value);
        return ["https:", "http:"].includes(u.protocol)
            ? u.href : "";
    } catch { return ""; }
};

const link = (url, label) => {
    const safe = safeUrl(url);
    return safe
        ? `<a href="${esc(safe)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`
        : "";
};

const confidenceLabel = {
    high: "Forte",
    medium: "Moyenne",
    low: "Faible"
};

function priceLabel(p) {
    if (p.pricing_type === "paid") return p.charge ? "Payant · " + p.charge : "Payant · montant inconnu";
    if (p.pricing_type === "included") return "Inclus dans le séjour";
    if (p.pricing_type === "free") return "Gratuit";
    return "Tarif inconnu";
}

function serviceLabel(s) {
    const access = s.access_type === "customers" ? "Réservé aux clients"
        : s.access_type === "public" ? "Public" : "Accès inconnu";
    const relation = s.relation === "owned" ? "Rattaché à ce spot" : "Proximité";
    const distance = s.distance_m == null ? "" : " · " + Math.round(s.distance_m) + " m";
    const owner = s.owner_spot_id && s.relation !== "owned" ? " · spot #" + s.owner_spot_id : "";
    return [s.name || s.service_type, s.service_type, relation + owner, access, priceLabel(s)].join(" · ") + distance;
}

let offset = 0;
let total = 0;
const limit = 50;
let activeRequest = 0;

function discoveries(kind, id, tags={}) {
    const labels={correct:"Correction",enrich:"Enrichissement",service:"Nouveau service",
        restrict:"Restriction",conflict:"Contradiction",delete:"Suppression proposée",
        history:"Retrait ou fusion",confirm:"Confirmation",near:"Service proche",review:"À vérifier",
        indirect:"Indice indirect"};
    const lines=Object.keys(labels).filter(k=>tags[k]).map(k=>labels[k]+" · "+tags[k]);
    if(!lines.length) return "";
    const text=lines[0]+(lines.length>1?" et "+(lines.length-1)+" autre"+(lines.length>2?"s":""):"");
    return `<button class="review-link" data-kind="${kind}" data-id="${id}" title="${esc(lines.join(" / "))}">${esc(text)} →</button>`;
}

async function get(url) {
    const r = await fetch(url);
    if (!r.ok) throw Object.assign(new Error(`HTTP ${r.status}`),{status:r.status});
    return r.json();
}

const filters = ["kind","scope","confidence","sort"];
// Use the typed primary key for an explicit ID. The list API also matches numbers in names.
async function exactPlace(kind,id,confidence){
    let d;
    try { d=await get(`/api/vsf/place/${kind}/${id}`); }
    catch(e){
        if([404,410].includes(e.status))return {total:0,places:[]};
        throw e;
    }
    const levels={all:["high","medium","low"],medium:["high","medium"],high:["high"]};
    const matches=d.matches.filter(m=>levels[confidence].includes(m.confidence));
    const count=level=>matches.filter(m=>m.confidence===level).length;
    const p=d.place;
    return {total:1, places:[{...p,target_type:kind,category:p.spot_type||p.service_type,
        discoveries:d.discoveries,documents:matches.length,high_count:count("high"),
        medium_count:count("medium"),low_count:count("low"),best_score:Math.max(0,...matches.map(m=>m.score))}]};
}
function updateAddress(kind, id, push=false) {
    const url = new URL(location.href);
    url.searchParams.delete("spot");
    url.searchParams.delete("service");
    if(kind) url.searchParams.set(kind, id);
    history[push ? "pushState" : "replaceState"](null,"",url);
}

async function loadPlaces() {
    const requestId = ++activeRequest;

    $("status").textContent = "Chargement...";
    $("prev").disabled = true;
    $("next").disabled = true;

    const q = $("query").value.trim();
    const ref = /^(spot|service)\s*#?(\d{1,10})$/i.exec(q);
    const params = new URLSearchParams();
    if(q) params.set("q",q);
    for (const key of filters) if($(key).selectedIndex>0) params.set(key,$(key).value);
    if(offset) params.set("offset",offset);
    history.replaceState(null,"",location.pathname+(params.size?"?"+params:""));
    searchSources(q,openDocument);
    const scope = $("scope").value==="auto" ? (q?"all":"matched") : $("scope").value;
    params.set("scope",scope);
    params.set("limit",limit);
    if(ref){
        params.set("q",ref[2]);
        params.set("kind",ref[1].toLowerCase());
    }
    $("rows").replaceChildren();
    $("page").textContent="";

    try {
        const data = ref && scope==="all"
            ? await exactPlace(ref[1].toLowerCase(),ref[2],$("confidence").value)
            : await get("/api/vsf/places?" + params);

        if (requestId !== activeRequest) return;

        total = data.total;

        $("status").textContent =
            `${fmt(total)} résultat${total>1?"s":""} VSF · ${({all:"Base complète",matched:"Avec documents historiques",zone:"Zone du benchmark"})[scope]} · La confiance concerne les documents historiques.`;

        $("rows").innerHTML = data.places.map(p => `
            <tr>
                <td>
                    <button class="place-link" data-kind="${p.target_type}" data-id="${p.id}">${esc(p.name||p.category||"Sans nom")}</button><br>
                    <small>${esc(p.target_type)} #${p.id}</small>
                    ${discoveries(p.target_type,p.id,p.discoveries)}
                </td>
                <td>${esc(p.category)}<br><small>${esc(priceLabel(p))}</small></td>
                <td>${fmt(p.documents)}</td>
                <td><span class="badge high">${fmt(p.high_count)}</span></td>
                <td><span class="badge medium">${fmt(p.medium_count)}</span></td>
                <td>${fmt(p.low_count)}</td>
                <td>${fmt(p.best_score)}</td>
                <td>
                    <button data-kind="${esc(p.target_type)}"
                        data-id="${p.id}">Ouvrir</button>
                </td>
            </tr>
        `).join("");

        $("page").textContent = total
            ? `${fmt(offset + 1)} - ${fmt(Math.min(offset + limit,total))} / ${fmt(total)}`
            : "0 résultat";

        $("prev").disabled = offset === 0;
        $("next").disabled = offset + limit >= total;

    } catch(e) {
        if(requestId===activeRequest) $("status").textContent = "Recherche VSF indisponible · " + e.message;
    }
}


const AI_PROMPT = `Que penses-tu de cette fiche VanSpot Finder au regard des informations documentaires disponibles ?

Faudrait-il la conserver, l'enrichir, la corriger ou la supprimer ?

Indique les informations nouvelles, les modifications pertinentes, les contradictions et les incertitudes.

Distingue les informations concernant directement le lieu de celles concernant uniquement son environnement. Ne propose pas de suppression sans justification suffisante. N'invente aucune information.`;

function removeContextUrls(value) {
    return String(value ?? "")
        .replace(/https?:\/\/[^\s<>"']+/gi, "[URL retirée]")
        .replace(/\bwww\.[^\s<>"']+/gi, "[URL retirée]");
}

function cleanContextObject(value) {
    if (Array.isArray(value)) {
        return value.map(cleanContextObject);
    }

    if (value !== null && typeof value === "object") {
        const result = {};

        for (const [key, val] of Object.entries(value)) {
            if (/url|website|href|^link$|^links$|^image$|^images$/i.test(key)) {
                continue;
            }

            result[key] = cleanContextObject(val);
        }

        return result;
    }

    return typeof value === "string"
        ? removeContextUrls(value)
        : value;
}


function compactNormalize(value) {
    return String(value ?? "")
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .toLowerCase()
        .replace(/\s+/g, " ")
        .trim();
}

function compactClean(value) {
    return String(value ?? "")
        .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
        .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
        .replace(/https?:\/\/[^\s<>"']+/gi, "")
        .replace(/\bwww\.[^\s<>"']+/gi, "")
        .replace(/\s+/g, " ")
        .trim();
}

function compactUsefulLines(content) {
    const seen = new Set();
    const result = [];

    const noise = /^(accueil|home|startseite|menu|recherche|search|suche|partager|share|teilen|fermer|close|annuler|cancel|description|prestations|capacity|capacities|capacit[e\u00e9]s?|localisation|location|lokalisierung|lieu sans nom|restaurants|activit[e\u00e9]s|agenda|newsletter|mentions l[e\u00e9]gales|plan du site|lire la suite)$/i;

    for (const raw of String(content || "").split(/\r?\n/)) {
        const line = compactClean(
            raw.replace(/^\s*[-#*]+\s*/, "")
        );

        const key = compactNormalize(line);

        if (!key || noise.test(key)) continue;
        if (/^(plan interactif|ouvrir l.itineraire|open the itinerary)/i.test(key)) continue;
        if (/^[\W_]+$/.test(line)) continue;
        if (seen.has(key)) continue;

        seen.add(key);
        result.push(line);
    }

    return result;
}

function compactValues(object) {
    if (Array.isArray(object)) {
        return object.map(compactValues)
            .filter(v => v !== null && v !== undefined && v !== "");
    }

    if (object && typeof object === "object") {
        const result = {};

        for (const [key, value] of Object.entries(object)) {
            if (/url|website|href|^link$|^links$|^image$|^images$|^@id$|^@context$/i.test(key)) {
                continue;
            }

            const cleaned = compactValues(value);

            if (
                cleaned === null ||
                cleaned === undefined ||
                cleaned === "" ||
                (Array.isArray(cleaned) && !cleaned.length) ||
                (typeof cleaned === "object" &&
                    !Array.isArray(cleaned) &&
                    !Object.keys(cleaned).length)
            ) continue;

            result[key] = cleaned;
        }

        return result;
    }

    return typeof object === "string"
        ? compactClean(object)
        : object;
}

function compactPlace(p) {
    const excluded = new Set([
        "source_id",
        "score_confiance",
        "admin_score",
        "content_locale",
        "created_at"
    ]);

    const result = {};

    for (const [key, value] of Object.entries(p)) {
        if (excluded.has(key)) continue;
        result[key] = value;
    }

    return compactValues(result);
}

function compactServices(services) {
    const seen = new Set();

    return services.filter(s => {
        const key = s.id ?? JSON.stringify(s);

        if (seen.has(key)) return false;

        seen.add(key);
        return true;
    }).map(serviceLabel);
}

function compactDocument(doc) {
    const lines = compactUsefulLines(
        doc.content || doc.full_content || ""
    );

    const seen = new Set(lines.map(compactNormalize));

    function add(label, value) {
        if (
            value === null ||
            value === undefined ||
            value === ""
        ) return;

        const cleaned = compactValues(value);

        if (
            typeof cleaned === "object" &&
            !Object.keys(cleaned).length
        ) return;

        const val = typeof cleaned === "object"
            ? JSON.stringify(cleaned)
            : String(cleaned);

        const key = compactNormalize(val);

        if (!key || seen.has(key)) return;

        // Avoid repeating a description already present
        // inside a longer paragraph.
        if (key.length > 20 &&
            [...seen].some(s => s.includes(key))) return;

        seen.add(key);
        lines.push(label + " : " + val);
    }

    add("Description", doc.description);

    for (const coord of doc.coordinates || []) {
        const lat = coord.latitude ?? coord.lat;
        const lon = coord.longitude ?? coord.lon;

        if (lat != null && lon != null) {
            add("Coordonnées GPS", `${lat}, ${lon}`);
        }
    }

    const excludedTypes = /^(website|webpage|searchaction|breadcrumblist|listitem|imageobject|organization|touristinformationcenter|postaladdress|geocoordinates|person)$/i;

    for (const entity of doc.entities || []) {
        const types = Array.isArray(entity.types)
            ? entity.types
            : [entity.types || ""];

        if (!types.length ||
            types.every(t => excludedTypes.test(t))) {
            continue;
        }

        add("Nom", entity.name);
        add("Description", entity.description);
        add("Téléphone", entity.telephone);
        add("Horaires et restrictions", entity.opening_hours);
        add("Horaires détaillés", entity.opening_hours_specification);
        add("Tarifs", entity.price_range);
        add("Offres", entity.offers);
        add("Équipements", entity.amenities);
        add("Gratuité", entity.is_accessible_for_free);
    }

    for (const address of doc.addresses || []) {
        const value = [
            address.street_address,
            address.postal_code,
            address.locality,
            address.country
        ].filter(Boolean).join(", ");

        add("Adresse candidate", value);
    }

    return lines.join("\n");
}


function renderAIContext(d) {
    const root = $("ai-context");

    if (!root) return;

    const p = d.place;
    const cache = new Map();

    root.innerHTML = `
        <h3>Analyse IA</h3>

        <p>
            Prépare un contexte complet ? transmettre ? ChatGPT
            pour analyser cette fiche.
        </p>

        <div class="ai-toolbar">
            <button type="button" id="ai-select-strong">
                Fortes uniquement
            </button>

            <button type="button" id="ai-select-relevant">
                Fortes + moyennes
            </button>

            <button type="button" id="ai-select-all">
                Tout sélectionner
            </button>

            <button type="button" id="ai-select-none">
                Tout d?sélectionner
            </button>
        </div>

        <details open>
            <summary>
                Documents ? transmettre (${d.matches.length})
            </summary>

            <div class="ai-source-list">
                ${d.matches.map(m => `
                    <label class="ai-source">
                        <input type="checkbox"
                            class="ai-document"
                            value="${Number(m.document_id)}"
                            ${m.confidence !== "low" ? "checked" : ""}>

                        <span>
                            <span class="badge ${esc(m.confidence)}">
                                ${esc(confidenceLabel[m.confidence])}
                            </span>

                            <strong>
                                ${esc(m.document_title || "Sans titre")}
                            </strong>

                            <small>
                                Score ${fmt(m.score)}/100
                            </small>
                        </span>
                    </label>
                `).join("") || "<p>Aucun document associ?.</p>"}
            </div>
        </details>

        
<div class="ai-options">

    <label for="ai-mode">
        <strong>Mode de préparation</strong>
    </label>

    <select id="ai-mode">
        <option value="compact">Informations utiles (compact)</option>
        <option value="clean">Contenu nettoyé</option>
        <option value="full">Texte intégral</option>
    </select>

    <label>
        <input type="checkbox" id="ai-services" checked>
        Inclure les services associés
    </label>

    <label>
        <input type="checkbox" id="ai-deduplicate" checked>
        Éviter les textes strictement identiques
    </label>

</div>

<label for="ai-prompt">
            <strong>Consigne d'analyse</strong>
        </label>

        <textarea id="ai-prompt" rows="7"></textarea>

        <div class="ai-toolbar">
            <button type="button" id="ai-generate">
                Générer le contexte
            </button>

            <button type="button" id="ai-copy" disabled>
                Copier le contexte complet
            </button>
        </div>

        <p id="ai-status" aria-live="polite">
            Sélectionne les documents puis g?n?re le contexte.
        </p>

        <textarea id="ai-output"
            rows="20"
            placeholder="Le contexte complet appara?tra ici."
            spellcheck="false"></textarea>

        <p id="ai-count"></p>
    `;

    $("ai-prompt").value = AI_PROMPT;

    const checkboxes = () =>
        Array.from(root.querySelectorAll(".ai-document"));

    function selectedMatches() {
        const selected = new Set(
            checkboxes()
                .filter(box => box.checked)
                .map(box => Number(box.value))
        );

        return d.matches.filter(m =>
            selected.has(Number(m.document_id))
        );
    }

    function updateCount() {
        const value = $("ai-output").value;
        const chars = value.length;
        const tokens = Math.ceil(chars / 4);

        $("ai-count").textContent =
            `${fmt(chars)} caractères | ` +
            `Environ ${fmt(tokens)} tokens`;

        $("ai-copy").disabled = !value.trim();
    }

    function selectDocuments(mode) {
        const allowed = new Set(
            d.matches.filter(m => {
                if (mode === "all") return true;
                if (mode === "none") return false;
                if (mode === "high") return m.confidence === "high";
                return m.confidence !== "low";
            }).map(m => Number(m.document_id))
        );

        checkboxes().forEach(box => {
            box.checked = allowed.has(Number(box.value));
        });

        markStale();
    }

    function markStale() {
        $("ai-status").textContent =
            `${selectedMatches().length} document(s) sélectionn?(s). ` +
            "G?n?re le contexte pour appliquer les changements.";

        $("ai-copy").disabled = true;
    }

    $("ai-select-strong").onclick =
        () => selectDocuments("high");

    $("ai-select-relevant").onclick =
        () => selectDocuments("relevant");

    $("ai-select-all").onclick =
        () => selectDocuments("all");

    $("ai-select-none").onclick =
        () => selectDocuments("none");

    root.querySelectorAll("input, select, #ai-prompt")
        .forEach(el => el.addEventListener("change", markStale));

    $("ai-output").addEventListener("input", updateCount);


    $("ai-generate").onclick = async () => {
        const selected = selectedMatches();
        const mode = $("ai-mode").value;
        const includeServices = $("ai-services").checked;
        const deduplicate = $("ai-deduplicate").checked;

        const generateButton = $("ai-generate");
        const output = $("ai-output");

        generateButton.disabled = true;
        $("ai-copy").disabled = true;

        try {
            const sections = [
                $("ai-prompt").value,
                "# FICHE VSF ACTUELLE\n" +
                "Type : " + d.kind + "\n" +
                JSON.stringify(compactPlace(p), null, 2)
            ];

            if (includeServices) {
                sections.push(
                    "# SERVICES ASSOCIÉS\n" +
                    compactServices(d.related_services).join("\n")
                );
            }

            const seenTexts = new Set();
            let included = 0;
            let duplicates = 0;
            let errors = 0;

            for (let i = 0; i < selected.length; i++) {
                const m = selected[i];

                $("ai-status").textContent =
                    `Chargement ${i + 1}/${selected.length}...`;

                try {
                    let doc = cache.get(m.document_id);

                    if (!doc) {
                        doc = await get(
                            `/api/vsf/document/${m.document_id}`
                        );

                        cache.set(m.document_id, doc);
                    }

                    let content;

                    if (mode === "full") {
                        content = doc.full_content || doc.content || "";
                    } else if (mode === "clean") {
                        content = doc.content || doc.full_content || "";
                    } else {
                        content = compactDocument(doc);
                    }

                    const key = compactNormalize(content);

                    if (deduplicate && key && seenTexts.has(key)) {
                        duplicates++;
                        continue;
                    }

                    if (key) seenTexts.add(key);

                    included++;

                    const parts = [
                        `# SOURCE ${included}`,
                        `Document ID : ${m.document_id}`,
                        `Titre : ${doc.title || m.document_title || ""}`,
                        `Langue : ${doc.language || "Inconnue"}`,
                        `Correspondance : ${m.score}/100`,
                        `Distance : ${m.distance_m == null
                            ? "Inconnue"
                            : Math.round(m.distance_m) + " m"}`,
                        `Collecte : ${doc.extracted_at || "Inconnue"}`
                    ];

                    if (doc.published_at) {
                        parts.push("Publication : " + doc.published_at);
                    }

                    if (doc.modified_at) {
                        parts.push("Modification : " + doc.modified_at);
                    }

                    parts.push(
                        "\n" + (content || "Aucun contenu extrait.")
                    );

                    sections.push(parts.join("\n"));

                } catch (error) {
                    errors++;

                    sections.push(
                        `Document ${m.document_id} non chargé : ${error.message}`
                    );
                }
            }

            output.value = removeContextUrls(
                sections.join("\n\n")
            );

            $("ai-status").textContent =
                `${included} source(s) | ` +
                `${duplicates} doublon(s) | ` +
                `${errors} erreur(s).`;

            updateCount();

        } finally {
            generateButton.disabled = false;
        }
    };

    $("ai-copy").onclick = async () => {
        const output = $("ai-output");

        try {
            await navigator.clipboard.writeText(output.value);
            $("ai-status").textContent =
                "Contexte complet copié dans le presse-papiers.";
        } catch {
            output.focus();
            output.select();

            const copied = document.execCommand("copy");

            $("ai-status").textContent = copied
                ? "Contexte complet copié."
                : "Texte sélectionn? : utilise Ctrl+C.";
        }
    };
}


let detailRequest=0;
async function openPlace(kind, id, push=true) {
    const token=++detailRequest;
    updateAddress(kind,id,push);
    $("place-title").textContent=(kind==="spot"?"Spot":"Service")+" #"+id;
    $("detail-content").textContent = "Chargement...";
    if(!$("detail").open) $("detail").showModal();
    $("detail").scrollTop=0;

    try {
        const d = await get(`/api/vsf/place/${kind}/${id}`);
        if(token!==detailRequest)return;
        const p = d.place;
        $("place-title").innerHTML=pointTitle({...p,kind,type:p.service_type||p.spot_type})+
            ` <small>· ${kind==="spot"?"Spot":"Service"} #${p.id}</small>`;

        const fields = [
            ["ID", p.id],
            ["Catégorie", p.spot_type || p.service_type],
            ["Latitude", p.lat],
            ["Longitude", p.lon],
            ["Tarification", priceLabel(p)],
            ...(kind === "service" ? [
                ["Accès", p.access_type === "customers" ? "Réservé aux clients" :
                    p.access_type === "public" ? "Public" : "Inconnu"],
                ["Spot de rattachement", p.owner_spot_id ? "#" + p.owner_spot_id : "Non renseigné"]
            ] : []),
            ["Horaires et restrictions", p.opening_hours],
            ...(kind === "spot" ? [["Séjour maximal", p.maxstay]] : []),
            ["Hauteur maximale", p.height_limit_m],
            ["Dernière modification", p.updated_at]
        ];

        const slug = String(p.name || "lieu")
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, "-")
            .replace(/^-+|-+$/g, "") || "lieu";

        const mapsUrl = kind === "spot"
            ? `https://vanspotfinder.com/fr/spots/${slug}-${p.id}`
            : `https://www.openstreetmap.org/?mlat=${p.lat}&mlon=${p.lon}#map=17/${p.lat}/${p.lon}`;

        $("detail-content").innerHTML = `
            <div class="actions place-menu">
                <button data-section="comparison" aria-pressed="true">Découvertes et OSM</button>
                <button data-section="archive" aria-pressed="false">Export VSF et documents historiques (${d.matches.length})</button>
                <a href="/vsf/carte?${new URLSearchParams({lat:p.lat,lon:p.lon,z:18,focus:kind+":"+p.id})}">Voir sur la carte →</a>
                ${kind==="service"&&p.owner_spot_id?`<button data-kind="spot" data-id="${p.owner_spot_id}">Voir le spot #${p.owner_spot_id} →</button>`:""}
            </div>
            <div id="comparison">Lecture des dossiers…</div>
            <div class="detail-grid" id="archive" hidden>
                <section>
                    <div class="card">
                        <h3>Fiche VSF de l’export local</h3>

                        ${fields.map(([label,value]) => `
                            <p><strong>${esc(label)} :</strong>
                            ${esc(value ?? "Non renseigné")}</p>
                        `).join("")}

                        <div class="actions">
                            ${link(p.website, "Site du lieu")}
                            ${link(mapsUrl, kind === "spot" ? "Ouvrir la fiche VanSpot Finder" : "Voir sur la carte")}
                        </div>

                        

                        <h3>Description</h3>
                        <div class="excerpt">${esc(p.description || "Aucune description")}</div>

                        <details>
                            <summary>Données complémentaires</summary>
                            <pre>${esc(JSON.stringify(p.raw,null,2))}</pre>
                        </details>
                    </div>

                    <div class="card">
                        <h3>Services associés (${d.related_services.length})</h3>
                        ${d.related_services.map(s => `
                            <p><button class="place-link" data-kind="service" data-id="${s.id}">${esc(serviceLabel(s))}</button></p>
                        `).join("") || "Aucun service associé affiché."}
                    </div>
                </section>

                <section>
                    <h3>Documents candidats historiques (${d.matches.length})</h3>

                    <label>
                        <input type="checkbox" id="show-low">
                        Afficher les correspondances faibles
                    </label>

                    <div id="match-list"></div>

                    <div id="ai-context" class="card ai-context"></div>
                </section>
            </div>
        `;

        const host=$("comparison");
        review.then(data=>{
            if(host.isConnected) comparison(host,data,kind,p,openDocument,openPlace);
        });
        function renderMatches() {
            const matches = d.matches.filter(m =>
                $("show-low").checked || m.confidence !== "low"
            );

            $("match-list").innerHTML = matches.map(m => `
                <article class="card">
                    <h3>${esc(m.document_title || "Sans titre")}</h3>

                    <span class="badge ${esc(m.confidence)}">
                        ${esc(confidenceLabel[m.confidence])}
                    </span>

                    <span>Score : ${fmt(m.score)}/100</span>

                    ${m.distance_m == null ? "" :
                        `<p>Distance : ${Math.round(m.distance_m)} m</p>`}

                    <p><small>${esc(m.reasons.join(" | "))}</small></p>

                    <div class="excerpt">${esc(m.excerpt || "Aucun extrait")}</div>

                    <div class="actions">
                        <button data-document="${m.document_id}">
                            Texte intégral
                        </button>
                        ${link(m.source_url,"Source originale")}
                    </div>
                </article>
            `).join("") || "<p>Aucun document pour ce niveau de confiance.</p>";
        }

        $("show-low").addEventListener("change", renderMatches);
        renderMatches();
        renderAIContext(d);

    } catch(e) {
        if(token!==detailRequest)return;
        $("detail-content").innerHTML=`<p>Fiche absente ou indisponible dans cet export · ${esc(e.message)}</p>
            <a href="/vsf/revue?${kind}=${id}">Rechercher l’identifiant dans la revue et les retraits →</a>`;
    }
}

async function openDocument(id) {
    $("document-content").textContent = "Chargement...";
    $("document").showModal();

    try {
        const d = await get(`/api/vsf/document/${id}`);

        $("document-content").innerHTML = `
            <h2>${esc(d.title || "Sans titre")}</h2>

            <p>${link(d.url,"Ouvrir la source originale")}</p>

            <p>
                ${esc(d.document_type || "")} -
                ${esc(d.language || "")}
            </p>

            <p>Date de collecte : ${esc(d.extracted_at || "Inconnue")}</p>

            <h3>Texte nettoyé</h3>
            <pre>${esc(d.content || "")}</pre>

            <details>
                <summary>Texte intégral extrait</summary>
                <pre>${esc(d.full_content || "")}</pre>
            </details>

            <details>
                <summary>Coordonnées et adresses</summary>
                <pre>${esc(JSON.stringify({
                    coordinates:d.coordinates,
                    addresses:d.addresses
                },null,2))}</pre>
            </details>
        `;

    } catch(e) {
        $("document-content").textContent = e.message;
    }
}

$("filters").addEventListener("submit", e => {
    e.preventDefault();
    offset = 0;
    loadPlaces();
});

$("prev").addEventListener("click", () => {
    offset = Math.max(0,offset-limit);
    loadPlaces();
});

$("next").addEventListener("click", () => {
    if (offset+limit<total) {
        offset += limit;
        loadPlaces();
    }
});

$("rows").addEventListener("click", e => {
    const b = e.target.closest("button[data-kind]");
    if (b) openPlace(b.dataset.kind,b.dataset.id);
});

$("detail-content").addEventListener("click", e => {
    const tab=e.target.closest("[data-section]");
    if(tab){
        for(const t of document.querySelectorAll("[data-section]")){
            t.setAttribute("aria-pressed",String(tab===t));
            $(t.dataset.section).hidden=tab!==t;
        }
    }
    const place=e.target.closest("button[data-kind]");
    if(place)openPlace(place.dataset.kind,place.dataset.id);
    const b = e.target.closest("button[data-document]");
    if (b) openDocument(b.dataset.document);
});

$("close-detail").onclick = () => $("detail").close();
$("detail").onclose = () => {
    detailRequest++;
    updateAddress();
};
$("close-document").onclick = () => $("document").close();

function restore(){
    const params=new URLSearchParams(location.search);
    $("query").value=params.get("q")||"";
    for(const key of filters){
        $(key).value=params.get(key);
        if($(key).selectedIndex<0)$(key).selectedIndex=0;
    }
    offset=Math.max(0,parseInt(params.get("offset"),10)||0);
    loadPlaces();
    const kind=["spot","service"].find(k=>/^[1-9]\d{0,9}$/.test(params.get(k)));
    if(kind)openPlace(kind,params.get(kind),false);
    else if($("detail").open)$("detail").close();
}
window.addEventListener("popstate",restore);
loadOverview();
restore();
