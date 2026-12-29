"use strict";

(() => {
    const pages = [["/vsf","Explorateur"], ["/vsf/carte","Carte"], ["/vsf/revue","Découvertes"],
        ["/vsf/osm","OSM Bretagne"], ["/","Documents"]];
    document.querySelector(".vsf-nav").innerHTML = `
        <nav aria-label="Explorateur VSF">
            <a class="vsf-brand" href="/vsf">
                <svg viewBox="0 0 32 32" width="30" height="30" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true">
                    <path d="M16 29S5 19 5 13a11 11 0 1 1 22 0c0 6-11 16-11 16z"/><path d="m8 16 6-8 4 6 2-3 4 5"/>
                </svg>VanSpot Finder
            </a>
            <div class="vsf-tabs">${pages.map(([url,label]) =>
                `<a href="${url}" ${url===location.pathname?'aria-current="page"':""}>${label}</a>`
            ).join("")}</div>
            <span id="stamp">Lecture seule · Copies locales</span>
        </nav>`;
})();
