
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
    // 8. ADICIONAR MARCADORES DAS FRANQUIAS
    // ==========================================

    const franquias = Array.isArray(window.franquiasMapa)
        ? window.franquiasMapa
        : [];

    // Ícone personalizado de casinha.
    const iconeFranquia = L.divIcon({
        className: "icone-franquia",
        html: `
            <div style="
                background: #ffffff;
                border: 2px solid #2563eb;
                border-radius: 50%;
                width: 38px;
                height: 38px;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 22px;
                box-shadow: 0 2px 6px rgba(0,0,0,0.25);
            ">🏠</div>
        `,
        iconSize: [42, 42],
        iconAnchor: [21, 21],
        popupAnchor: [0, -20]
    });

    franquias.forEach(function (franquia) {

        const latitude = Number(franquia.latitude);
        const longitude = Number(franquia.longitude);

        if (!coordenadasValidas(latitude, longitude)) {
            return;
        }

        const nome = escapar(
            franquia.nome || "Franquia sem nome"
        );

        const cnpj = escapar(
            franquia.cnpj || "Não informado"
        );

        const responsavel = escapar(
            franquia.responsavel || "Não informado"
        );

        const imovel = escapar(
            franquia.imovel_nome || "Imóvel não informado"
        );

        const marcador = L.marker(
            [latitude, longitude],
            { icon: iconeFranquia }
        ).addTo(mapa);

        const popup = `
            <div class="popup-imovel">

                <h3>🏠 ${nome}</h3>

                <p>
                    <strong>CNPJ:</strong> ${cnpj}
                </p>

                <p>
                    <strong>Franqueado:</strong>
                    ${responsavel}
                </p>

                <p>
                    <strong>Imóvel:</strong> ${imovel}
                </p>

                <button
                    type="button"
                    onclick="abrirDashboardFranquia('${escapar(franquia.id)}')"
                    class="botao">
                    Ver histórico financeiro
                </button>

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


    // ==========================================
    // 11. DASHBOARD FINANCEIRO DAS FRANQUIAS
    // ==========================================

    let franquiaAtual = null;
    let opcoesImoveisCarregadas = false;

    const painelFranquia = document.getElementById(
        "dashboard-franquia"
    );

    const seletorImovel = document.getElementById(
        "filtro-franquia-imovel"
    );

    const seletorCompetencia = document.getElementById(
        "filtro-franquia-competencia"
    );


    // Formata valores em reais.
    function formatarMoeda(valor) {

        return Number(valor || 0).toLocaleString(
            "pt-BR",
            {
                style: "currency",
                currency: "BRL"
            }
        );

    }


    // Formata datas para o padrão brasileiro.
    function formatarData(valor) {

        if (!valor) {
            return "—";
        }

        const partes = String(valor).split("-");

        if (partes.length !== 3) {
            return escapar(valor);
        }

        return `${partes[2]}/${partes[1]}/${partes[0]}`;

    }


    // Abre o painel da franquia selecionada.
    window.abrirDashboardFranquia = async function(id) {

        franquiaAtual = id;
        opcoesImoveisCarregadas = false;

        seletorImovel.innerHTML =
            '<option value="">Todos os imóveis</option>';

        seletorCompetencia.value = "";

        painelFranquia.style.display = "block";

        document.getElementById(
            "dashboard-franquia-nome"
        ).textContent = "Carregando...";

        document.getElementById(
            "dashboard-franquia-cnpj"
        ).textContent = "";

        document.getElementById(
            "dashboard-franquia-responsavel"
        ).textContent = "";

        document.getElementById(
            "tabela-pagamentos-franquia"
        ).innerHTML = `
            <tr>
                <td colspan="7">Carregando pagamentos...</td>
            </tr>
        `;

        painelFranquia.scrollIntoView({
            behavior: "smooth",
            block: "start"
        });

        await window.carregarPagamentosFranquia();

    };


    // Busca os pagamentos no Flask.
    window.carregarPagamentosFranquia = async function() {

        if (!franquiaAtual) {
            return;
        }

        const tabela = document.getElementById(
            "tabela-pagamentos-franquia"
        );

        tabela.innerHTML = `
            <tr>
                <td colspan="7">Consultando pagamentos...</td>
            </tr>
        `;

        const competencia = seletorCompetencia.value;
        const imovelId = seletorImovel.value;

        const parametros = new URLSearchParams();

        if (competencia) {
            parametros.set("competencia", competencia);
        }

        if (imovelId) {
            parametros.set("imovel_id", imovelId);
        }

        try {

            const resposta = await fetch(
                `/api/franquias/${encodeURIComponent(franquiaAtual)}/pagamentos?${parametros.toString()}`
            );

            if (!resposta.ok) {
                throw new Error("Não foi possível consultar os pagamentos.");
            }

            const dados = await resposta.json();

            // Informações da franquia.
            document.getElementById(
                "dashboard-franquia-nome"
            ).textContent = dados.franquia.nome;

            document.getElementById(
                "dashboard-franquia-cnpj"
            ).textContent = "CNPJ: " + dados.franquia.cnpj;

            document.getElementById(
                "dashboard-franquia-responsavel"
            ).textContent = "Franqueado: " + dados.franquia.responsavel;


            // Preenche a lista de imóveis na primeira consulta.
            if (!opcoesImoveisCarregadas) {

                const respostaCompleta = await fetch(
                    `/api/franquias/${encodeURIComponent(franquiaAtual)}/pagamentos`
                );

                if (!respostaCompleta.ok) {
                    throw new Error("Não foi possível carregar os imóveis.");
                }

                const dadosCompletos = await respostaCompleta.json();

                const imoveis = new Map();

                dadosCompletos.pagamentos.forEach(function(pagamento) {

                    if (pagamento.imovel_id) {
                        imoveis.set(
                            String(pagamento.imovel_id),
                            pagamento.imovel_nome
                        );
                    }

                });

                imoveis.forEach(function(nome, id) {

                    const opcao = document.createElement("option");

                    opcao.value = id;
                    opcao.textContent = nome;

                    seletorImovel.appendChild(opcao);

                });

                opcoesImoveisCarregadas = true;

            }


            // Atualiza o resumo financeiro.
            const pagamentos = dados.pagamentos;

            const total = pagamentos.reduce(
                (soma, pagamento) => soma + Number(pagamento.valor || 0),
                0
            );

            document.getElementById(
                "total-pagamentos-franquia"
            ).textContent = formatarMoeda(total);

            document.getElementById(
                "quantidade-pagamentos-franquia"
            ).textContent = pagamentos.length;


            // Exibe o histórico.
            if (pagamentos.length === 0) {

                tabela.innerHTML = `
                    <tr>
                        <td colspan="7">
                            Nenhum pagamento encontrado para os filtros selecionados.
                        </td>
                    </tr>
                `;

                return;

            }

            tabela.innerHTML = pagamentos.map(function(pagamento) {

                return `
                    <tr>
                        <td>${escapar(pagamento.imovel_nome)}</td>
                        <td>${escapar(pagamento.descricao)}</td>
                        <td>${escapar(pagamento.competencia)}</td>
                        <td>${formatarData(pagamento.vencimento)}</td>
                        <td>${formatarData(pagamento.data_pagamento)}</td>
                        <td>${formatarMoeda(pagamento.valor)}</td>
                        <td>${escapar(pagamento.status)}</td>
                    </tr>
                `;

            }).join("");

        } catch (erro) {

            console.error("Erro no dashboard da franquia:", erro);

            tabela.innerHTML = `
                <tr>
                    <td colspan="7">
                        Não foi possível carregar o histórico financeiro.
                    </td>
                </tr>
            `;

        }

    };


    // Fecha o painel financeiro.
    window.fecharDashboardFranquia = function() {

        painelFranquia.style.display = "none";

        franquiaAtual = null;

    };


    // ==========================================
    // 12. CONFIRMAÇÃO
    // ==========================================

    console.log("Mapa carregado com sucesso!");

    console.log(
        "Total de marcadores:",
        marcadores.length
    );

});

