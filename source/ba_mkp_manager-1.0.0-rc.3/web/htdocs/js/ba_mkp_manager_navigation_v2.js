
// BA_MKP_MANAGER_NAVIGATION_V3

(function () {

    "use strict";

    if (!location.pathname.endsWith(
        "/ba_mkp_manager.py"
    )) return;

    const target = new URL(
        "ba_mkp_manager.py",
        location.href
    );

    target.search = "";
    target.hash = "";

    // BA_MKP_PORTABLE_NAVIGATION_V9

    const siteMatch = location.pathname.match(
        /\/([A-Za-z0-9_]+)\/check_mk\/ba_mkp_manager\.py$/
    );

    const site = siteMatch ? siteMatch[1] : "";

    const siteTitle = site
        ? site.charAt(0).toUpperCase()
            + site.slice(1).toLowerCase()
        : "";

    const managerTitle = siteTitle
        ? "Extension management - " + siteTitle
        : "";

    function init() {

        const candidates = Array.from(
            document.querySelectorAll(
                "h1, h2, header a, header span, " +
                ".page_title, .page-title, " +
                "#page_title, .title, .breadcrumb a"
            )
        );

        for (const element of candidates) {

            const text = element.textContent.trim();

            if (
                text !== "MKP Update Manager" &&
                (!managerTitle || text !== managerTitle)
            ) continue;

            if (element.closest(
                "[data-ba-mkp-home]"
            )) continue;

            if (element.localName === "a") {

                element.href = target.href;
                element.dataset.baMkpHome = "1";
                continue;

            }

            if (element.querySelector("a")) continue;

            const link = document.createElement("a");

            link.href = target.href;
            link.dataset.baMkpHome = "1";

            link.style.cssText =
                "font:inherit;color:inherit;" +
                "text-decoration:none;cursor:pointer";

            link.title = "Return to MKP Update Manager";

            while (element.firstChild) {
                link.appendChild(element.firstChild);
            }

            element.appendChild(link);

            link.addEventListener("pointerenter", () => {
                link.style.textDecoration = "underline";
            });

            link.addEventListener("pointerleave", () => {
                link.style.textDecoration = "none";
            });

        }

    }

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded", init, {once:true}
        );
    } else {
        init();
    }

})();
