import {findGroups, index, readReview} from "./revue.js";

const $ = id => document.getElementById(id);
const fmt = n => Number(n).toLocaleString("fr-FR");
const day = v => new Date(v).toLocaleDateString("fr-FR");
const reviewUrl = "/vsf/revue";
const osmUrl = "/vsf/osm";
const osmApi = "/api/osm/bretagne";

async function read(path) {
    const response = await fetch(path);
    if (!response.ok) throw Error(response.status);
    return response.json();
}

function overview(container, title, url, rows) {
    const heading = document.createElement("a");
    heading.href = url;
    heading.textContent = title + " →";
    container.replaceChildren(heading);
    for (const [label, value, params] of rows) {
        const a = document.createElement("a");
        a.href = url + "?" + new URLSearchParams(params);
        const count = document.createElement("strong");
        count.textContent = fmt(value ?? 0);
        a.append(count, label);
        container.append(a);
    }
}

export const review = readReview().then(data => {
    data.groups.forEach(index);
    const rows = [["Corrections","correct"],["Enrichissements","enrich"],
        ["Contradictions","conflict"],["Nouveaux spots","spot"],["Nouveaux services","service"]];
    overview($("review-overview"), fmt(data.groups.length)+" dossiers", reviewUrl,
        rows.map(([label, type]) => [label, data.counts[type], {type}]));
    const pages = new Set(data.groups.flatMap(g=>g.docs.map(d=>d.id)));
    $("review-date").textContent = "Revue sur la copie Docker du " + day(data.meta.date) +
        " · " + fmt(pages.size) + " documents distincts. Un dossier peut figurer dans plusieurs catégories.";
    return data;
}).catch(() => {
    $("review-overview").textContent = "Revue indisponible";
    return null;
});

export function loadOverview() {
    read("/api/vsf/stats").then(s => {
        $("snapshot").textContent = fmt(s.spots) + " spots et " + fmt(s.services) +
            " services · Export VSF du " + day(s.snapshot_utc);
        $("stats").textContent = "Rapprochements historiques sur " + fmt(s.matched_places) +
            " lieux · " + fmt(s.confidence.high) + " forts · " + fmt(s.confidence.medium) +
            " moyens · " + fmt(s.confidence.low) + " faibles.";
    }).catch(() => $("snapshot").textContent = "Statistiques VSF indisponibles");

    read(osmApi+"?status=changed").then(({meta:m,total}) => {
        overview($("osm-overview"), "OSM Bretagne", osmUrl, [
            ["Écarts de tags",total,{status:"changed"}],
            ["Candidats",m.status.candidate,{status:"candidate"}],
            ["Schémas à vérifier",m.status.schema,{status:"schema"}]
        ]);
        $("osm-date").textContent = "OpenStreetMap Bretagne du " + day(m.date) +
            " · Séquence " + m.sequence + " · " + fmt(m.count) + " objets · " +
            fmt(m.linked_ids.spot) + " spots et " + fmt(m.linked_ids.service) + " services VSF reliés.";
    }).catch(() => $("osm-overview").textContent = "Index Bretagne indisponible");
}

// Keep each source independent. A failed search must not hide the other results.
export function searchSources(q,openDocument) {
    const box = $("cross-results");
    box.replaceChildren();
    box.hidden = !q;
    if (!q) return;
    const query = "?" + new URLSearchParams({q});
    function result(label, path, promise) {
        const anchor = document.createElement("a");
        anchor.href = path + query;
        anchor.textContent = label + "…";
        box.append(anchor);
        promise.then(([count, name]) => {
            const title = document.createElement("strong");
            title.textContent = label + " · " + fmt(count) + " →";
            anchor.replaceChildren(title);
            if (name) anchor.append(name);
        }).catch(() => anchor.textContent = label + " · Indisponible");
    }
    const ref=/^(spot|service|g)\s*#?(\d{1,10})$/i.exec(q);
    const groups = review.then(data => findGroups(data.groups, q));
    result("Dossiers", reviewUrl, groups.then(list => [list.length, list[0]?.info.nom]));
    result("OSM Bretagne", osmUrl, read(osmApi+query).then(d =>
        [d.total, d.items[0]?.name || d.items[0]?.key]));
    if (!ref) {
        result("Documents · estimation", "/", read("/api/search"+query+"&limit=1").then(d =>
            [d.estimatedTotalHits, d.hits[0]?.title]));
        return;
    }
    // VSF IDs and group numbers are local keys, not full-text search terms.
    const docs = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = "Documents de la revue…";
    docs.append(summary);
    box.append(docs);
    groups.then(list => {
        const service = ref[1].toLowerCase()==="service" ? Number(ref[2]) : null;
        const pages = new Map();
        for (const g of list) {
            for (const d of g.docs) {
                if (service!==null && !g.facts.some(f=>f.services.includes(service) && Number(f.document)===Number(d.id))) continue;
                pages.set(d.id,d);
            }
        }
        summary.textContent = "Documents de la revue · " + pages.size;
        for (const d of pages.values()) {
            const button = document.createElement("button");
            button.className = "place-link";
            button.textContent = "Lire le document " + d.id + " →";
            button.onclick = () => openDocument(d.id);
            docs.append(button);
        }
        if(!pages.size) docs.append("Aucun document associé dans la revue.");
    }).catch(() => summary.textContent = "Documents de la revue indisponibles");
}
