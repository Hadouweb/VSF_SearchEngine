const $ = id => document.getElementById(id);

let offset = 0;
const limit = 20;
let requestNumber = 0;

function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
}

async function getJSON(url) {
    const response = await fetch(url);
    if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
    }
    return response.json();
}

function safeLink(url, label) {
    const link = element("a", label);

    try {
        const parsed = new URL(url, location.origin);

        if (["http:", "https:"].includes(parsed.protocol)) {
            link.href = parsed.href;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
        }
    } catch (_) {}

    return link;
}

function updateFilter(id, values) {
    const select = $(id);
    const previous = select.value;

    while (select.options.length > 1) {
        select.remove(1);
    }

    const entries = Object.entries(values || {});

    if (previous && !entries.some(([v]) => v === previous)) {
        entries.push([previous, 0]);
    }

    for (const [value, count] of entries) {
        const option = element(
            "option", `${value} (${count})`
        );
        option.value = value;
        select.append(option);
    }

    select.value = previous;
}

async function search() {

    const currentRequest = ++requestNumber;

    $("summary").textContent = "Recherche en cours...";

    const params = new URLSearchParams({
        q: $("query").value,
        limit,
        offset
    });

    for (const field of [
        "language", "document_type", "domain", "category"
    ]) {
        if ($(field).value) {
            params.set(field, $(field).value);
        }
    }

    const doc = new URLSearchParams(location.search).get("document");
    const address = new URLSearchParams(params);
    if(doc) address.set("document",doc);
    history.replaceState(null, "", "?" + address);
    try {

        const data = await getJSON("/api/search?" + params);

        if (currentRequest !== requestNumber) return;

        $("results").replaceChildren();

        $("summary").textContent =
            `${data.estimatedTotalHits} résultats estimés` +
            ` - ${data.processingTimeMs} ms`;

        for (const hit of data.hits) {

            const card = element("article", undefined, "card");

            card.append(
                element("div", hit.domain, "source")
            );

            const title = element("h2", hit.title);

            title.onclick = () => showDocument(hit.id);

            card.append(title);

            for (const badge of [
                hit.document_type,
                hit.language,
                ...(hit.categories || [])
            ]) {
                card.append(element("span", badge, "badge"));
            }

            card.append(element(
                "p",
                hit._formatted?.content || hit.content || ""
            ));

            card.append(element(
                "div",
                `Score documentaire : ${hit.relevance_score}`,
                "source"
            ));

            card.append(safeLink(hit.url, "Source originale"));

            const details = element("button", "Consulter");

            details.style.marginLeft = "15px";
            details.onclick = () => showDocument(hit.id);

            card.append(details);

            $("results").append(card);
        }

        const facets = data.facetDistribution || {};

        updateFilter("language", facets.language);
        updateFilter("document_type", facets.document_type);
        updateFilter("domain", facets.domain);
        updateFilter("category", facets.categories);

        $("previous").disabled = offset === 0;
        $("next").disabled =
            offset + limit >= data.estimatedTotalHits;

    } catch (error) {

        $("summary").textContent =
            "Erreur de recherche : " + error.message;
    }
}

function addSection(parent, title, content) {

    const section = element("details");

    section.append(element("summary", title));
    section.append(element("pre", content));

    parent.append(section);
}

let reviewData;
async function showDocument(id) {

    try {

        const doc = await getJSON("/api/documents/" + id);

        const panel = $("detail-content");

        panel.replaceChildren();

        panel.append(element(
            "h2", doc.title || doc.url
        ));

        panel.append(safeLink(doc.url, "Source originale"));
        const refs = element("div", "", "references");
        panel.append(refs);
        reviewData ??= getJSON("/api/vsf/revue");
        reviewData.then(({groups})=>{
            for(const g of groups.filter(g=>g.docs.some(d=>Number(d.id)===Number(id)))) {
                const a=element("a","G"+g.info.groupe+" · "+g.info.nom+" →");
                a.href="/vsf/revue?groupe="+g.info.groupe;
                refs.append(a);
                if(g.info.spot){
                    const spot=element("a","Fiche VSF #"+g.info.spot+" →");
                    spot.href="/vsf?spot="+g.info.spot;
                    refs.append(spot);
                }
            }
        }).catch(()=>refs.textContent="Revue indisponible");

        if (doc.raw_file_path) {

            const raw = element("a", "Telecharger le fichier original");

            raw.href = `/api/documents/${id}/raw`;
            raw.style.display = "block";
            raw.style.marginTop = "12px";

            panel.append(raw);
        }

        panel.append(element("h3", "Contenu principal"));
        panel.append(element("pre", doc.content || ""));

        addSection(
            panel, "Texte integral",
            doc.full_content || ""
        );

        addSection(
            panel, "Coordonnees GPS",
            JSON.stringify(doc.coordinates, null, 2)
        );

        addSection(
            panel, "Adresses",
            JSON.stringify(doc.addresses, null, 2)
        );

        addSection(
            panel, "References des images",
            JSON.stringify(doc.images, null, 2)
        );

        addSection(
            panel, "Liens decouverts",
            JSON.stringify(doc.links, null, 2)
        );

        addSection(
            panel, "Donnees structurees",
            JSON.stringify(doc.structured_data, null, 2)
        );

        addSection(
            panel, "Metadonnees",
            JSON.stringify(doc.metadata, null, 2)
        );

        const url=new URL(location.href);
        url.searchParams.set("document",id);
        history.replaceState(null,"",url);
        $("detail").showModal();

    } catch (error) {

        alert(error.message);
    }
}

$("search-form").onsubmit = event => {
    event.preventDefault();
    offset = 0;
    search();
};

for (const field of [
    "language", "document_type", "domain", "category"
]) {
    $(field).onchange = () => {
        offset = 0;
        search();
    };
}

$("previous").onclick = () => {
    offset = Math.max(0, offset - limit);
    search();
};

$("next").onclick = () => {
    offset += limit;
    search();
};

$("close-detail").onclick = () => $("detail").close();
$("detail").onclose = () => {
    const url=new URL(location.href);
    url.searchParams.delete("document");
    history.replaceState(null,"",url);
};

getJSON("/api/stats").then(stats => {
    $("stats").textContent =
        `${stats.documents} documents | ` +
        `${stats.domains} domaines | ` +
        `${stats.document_images} references d'images | ` +
        `${stats.document_links} liens`;
}).catch(console.error);

const initial = new URLSearchParams(location.search);
if (/^\d+$/.test(initial.get("document"))) showDocument(initial.get("document"));
$("query").value = initial.get("q") || "";
offset = Math.max(0, parseInt(initial.get("offset"), 10) || 0);
for (const field of ["language", "document_type", "domain", "category"]) {
    const value = initial.get(field);
    if (value) $(field).add(new Option(value, value, true, true));
}
search();
