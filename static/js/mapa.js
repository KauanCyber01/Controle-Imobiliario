
document.addEventListener("DOMContentLoaded", function () {

    // ==========================================
    // 1. VERIFICAR O ELEMENTO DO MAPA
    // ==========================================

    const elementoMapa = document.getElementById("mapa");

    if (!elementoMapa) {
        return;
    }

    if (typeof L === "undefined") {

        console.error("Biblioteca Leaflet não encontrada.");

        elementoMapa.innerHTML =
            "<p>Não foi possível carregar o mapa.</p>";

        return;
    }


    // ==========================================
    // 2. RECEBER OS IMÓVEIS DO FLASK
    // ==========================================

    const imoveis = Array.isArray(window.imoveisMapa)
        ? window.imoveisMapa
        : [];


    // ==========================================
    // 3. CRIAR O MAPA
    // ==========================================

    const mapa = L.map("mapa").setView(
        [-14.2350, -51.9253],
        4
    );


    // ==========================================
    // 4. OPENSTREETMAP
    // ==========================================

    L.tileLayer(
        "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        {
            attribution:
                '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',

            maxZoom: 19
        }
    ).addTo(mapa);


    // ==========================================
    // 5. VALIDAR COORDENADAS
    // ==========================================

    function coordenadasValidas(latitude, longitude) {

        return (
            Number.isFinite(latitude) &&
            Number.isFinite(longitude) &&
            latitude >= -90 &&
            latitude <= 90 &&
            longitude >= -180 &&
            longitude <= 180 &&
            (latitude !== 0 || longitude !== 0)
        );

    }


    // ==========================================
    // 6. PROTEGER TEXTOS DO POPUP
    // ==========================================

    function escapar(texto) {

        return String(texto ?? "").replace(
            /[&<>"']/g,
            function (caractere) {

                const entidades = {
                    "&": "&amp;",
                    "<": "&lt;",
                    ">": "&gt;",
                    '"': "&quot;",
                    "'": "&#039;"
                };

                return entidades[caractere];

            }
        );

    }


    // ==========================================
    // 7. ADICIONAR MARCADORES
    // ==========================================

    const marcadores = [];

    imoveis.forEach(function (imovel) {

        const latitude = Number(imovel.Latitude);

        const longitude = Number(imovel.Longitude);

        if (!coordenadasValidas(latitude, longitude)) {
            return;
        }


        // DADOS DO IMÓVEL

        const nome = escapar(
            imovel.Nome || "Imóvel sem nome"
        );

        const endereco = escapar(
            imovel.Endereco || "Endereço não informado"
        );

        const cidade = escapar(
            imovel.Cidade || "Cidade não informada"
        );

        const estado = escapar(
            imovel.Estado || ""
        );

        const codigo = escapar(
            imovel.Codigo || "Não informado"
        );

        const status = escapar(
            imovel.Status || "Não informado"
        );


        // CRIAR MARCADOR

        const marcador = L.marker([
            latitude,
            longitude
        ]).addTo(mapa);


        // POPUP DO IMÓVEL

        const popup = `

            <div class="popup-imovel">

                <h3>${nome}</h3>

                <p>
                    <strong>Código:</strong>
                    ${codigo}
                </p>

                <p>
                    <strong>Endereço:</strong>
                    ${endereco}
                </p>

                <p>
                    <strong>Cidade:</strong>
                    ${cidade} ${estado}
                </p>

                <p>
                    <strong>Status:</strong>
                    ${status}
                </p>

            </div>

        `;

        marcador.bindPopup(popup);

        marcadores.push(marcador);

    });


    // ==========================================
    // 8. CENTRALIZAR NOS IMÓVEIS
    // ==========================================

    if (marcadores.length > 0) {

        const grupo = L.featureGroup(marcadores);

        mapa.fitBounds(
            grupo.getBounds(),
            {
                padding: [40, 40],
                maxZoom: 15
            }
        );

    }


    // ==========================================
    // 9. AJUSTAR TAMANHO
    // ==========================================

    setTimeout(function () {

        mapa.invalidateSize();

    }, 200);


    // ==========================================
    // 10. CONFIRMAÇÃO
    // ==========================================

    console.log("Mapa carregado com sucesso!");

    console.log(
        "Total de imóveis mapeados:",
        marcadores.length
    );

});
