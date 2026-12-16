
// BA_MKP_SORTABLE_TABLES

(function(){

    "use strict";

    if(!location.pathname.endsWith(
        "/ba_mkp_manager.py"
    )) return;

    const collator = new Intl.Collator(
        undefined,
        {
            numeric:true,
            sensitivity:"base"
        }
    );

    function normalize(value){

        return String(value || "")
            .replace(/\s+/g," ")
            .trim();
    }

    function compare(a,b,heading){

        a=normalize(a);
        b=normalize(b);

        const missing=v=>
            v==="" || v==="-" || v==="N/A";

        if(missing(a)&&missing(b))return 0;
        if(missing(a))return 1;
        if(missing(b))return -1;

        if(heading==="Status"){

            const priority={
                "update available":0,
                "error":1,
                "not checked":2,
                "no source":3,
                "enabled inactive":4,
                "disabled duplicate":5,
                "disabled":6,
                "up to date":7
            };

            const pa=priority[a.toLowerCase()]??20;
            const pb=priority[b.toLowerCase()]??20;

            if(pa!==pb)return pa-pb;
        }

        return collator.compare(a,b);
    }

    function initialize(){

        const context=document.getElementById(
            "ba-mkp-table-context"
        );

        if(!context)return;

        const account=context.dataset.user||"unknown";

        const style=document.createElement("style");

        style.textContent=`
            .ba-mkp-sort-button {
                border:0;
                background:transparent;
                color:inherit;
                font:inherit;
                cursor:pointer;
                padding:0;
                text-align:left;
                white-space:nowrap;
            }

            .ba-mkp-sort-button:hover {
                color:#9bc8ee;
            }

            .ba-mkp-sort-button:focus-visible {
                outline:2px solid #8ebcf0;
                outline-offset:3px;
            }

            .ba-mkp-table-tools {
                display:flex;
                align-items:center;
                justify-content:space-between;
                flex-wrap:wrap;
                gap:12px;
                margin:10px 0;
            }

            .ba-mkp-search {
                min-width:220px;
                max-width:100%;
                box-sizing:border-box;
                background:transparent;
                color:inherit;
                border:1px solid #687078;
                border-radius:4px;
                padding:7px 10px;
                font:inherit;
            }

            .ba-mkp-search-count {
                opacity:.75;
                font-size:12px;
            }
        `;

        document.head.appendChild(style);

        for(const table of document.querySelectorAll(
            "table.data"
        )){

            if(table.dataset.baSortable==="1")continue;

            const header=table.tHead?.rows[0];
            const body=table.tBodies[0];

            if(!header||!body)continue;

            const headings=Array.from(
                header.cells,
                cell=>normalize(cell.textContent)
            );

            if(!headings.includes("Name") &&
               !headings.includes("Package"))
                continue;

            // Only enhance actual package tables.
            if(!headings.some(h=>
                [
                    "Installed",
                    "Version",
                    "Stored version",
                    "Previous version",
                    "Status",
                    "Target version"
                ].includes(h)
            ))continue;

            table.dataset.baSortable="1";

            const storageKey=[
                "ba-mkp-sort",
                location.pathname,
                account,
                headings.join("|")
            ].join(":");

            const rows=Array.from(body.rows);

            const sortable=new Map();

            let current=null;

            const ignored=new Set([
                "Action",
                "Actions",
                "Contents",
                "Update",
                "Repository",
                "SHA256"
            ]);

            function save(){

                try{
                    localStorage.setItem(
                        storageKey,
                        JSON.stringify(current)
                    );
                }catch(e){}
            }

            function updateHeaders(){

                for(const [index,item] of sortable){

                    const selected=
                        current?.index===index;

                    item.arrow.textContent=
                        selected
                            ?(current.asc?" ↑":" ↓")
                            :" ↕";

                    item.cell.setAttribute(
                        "aria-sort",
                        selected
                            ?(current.asc
                                ?"ascending"
                                :"descending")
                            :"none"
                    );
                }
            }

            function sortRows(index,asc){

                if(!sortable.has(index))return;

                current={index,asc};

                rows.sort((a,b)=>{

                    const av=normalize(
                        a.cells[index]?.textContent
                    );

                    const bv=normalize(
                        b.cells[index]?.textContent
                    );

                    // Missing values always last.
                    const empty=v=>
                        !v||v==="-"||v==="N/A";

                    if(empty(av)!==empty(bv))
                        return empty(av)?1:-1;

                    return compare(
                        av,bv,headings[index]
                    )*(asc?1:-1);
                });

                // Move the original DOM nodes.
                // Do not recreate action links or buttons.

                const fragment=
                    document.createDocumentFragment();

                for(const row of rows)
                    fragment.appendChild(row);

                body.appendChild(fragment);

                updateHeaders();
                save();
            }

            headings.forEach((heading,index)=>{

                if(!heading||ignored.has(heading))
                    return;

                const cell=header.cells[index];

                const button=
                    document.createElement("button");

                button.type="button";
                button.className="ba-mkp-sort-button";

                button.appendChild(
                    document.createTextNode(heading)
                );

                const arrow=
                    document.createElement("span");

                arrow.textContent=" ↕";
                arrow.style.opacity=".65";

                button.appendChild(arrow);

                button.addEventListener("click",()=>{

                    const asc=current?.index===index
                        ?!current.asc
                        :true;

                    sortRows(index,asc);
                });

                cell.replaceChildren(button);

                sortable.set(index,{
                    cell,button,arrow
                });
            });

            updateHeaders();

            try{

                const saved=JSON.parse(
                    localStorage.getItem(storageKey)
                    ||"null"
                );

                if(
                    saved &&
                    Number.isInteger(saved.index) &&
                    typeof saved.asc==="boolean" &&
                    sortable.has(saved.index)
                ){

                    sortRows(saved.index,saved.asc);
                }

            }catch(e){}

            // Live filtering of existing rows.

            const toolbar=document.createElement("div");

            toolbar.className="ba-mkp-table-tools";

            const input=document.createElement("input");

            input.type="search";
            input.className="ba-mkp-search";
            input.placeholder="Search packages...";
            input.autocomplete="off";

            input.setAttribute(
                "aria-label",
                "Search packages"
            );

            const count=document.createElement("span");

            count.className="ba-mkp-search-count";

            function filter(){

                const query=normalize(
                    input.value
                ).toLowerCase();

                let visible=0;

                for(const row of rows){

                    const text=normalize(
                        row.textContent
                    ).toLowerCase();

                    const show=!query||
                        text.includes(query);

                    row.hidden=!show;

                    if(show)visible++;
                }

                count.textContent=
                    visible+" / "+rows.length+
                    " packages";
            }

            input.addEventListener("input",filter);

            toolbar.append(input,count);

            table.parentElement.insertBefore(
                toolbar,table
            );

            filter();
        }
    }

    if(document.readyState==="loading"){

        document.addEventListener(
            "DOMContentLoaded",
            initialize,
            {once:true}
        );

    }else{

        initialize();
    }

})();
