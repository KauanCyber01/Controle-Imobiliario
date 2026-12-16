
from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    jsonify
)

import os

from datetime import datetime, date, timedelta, time, timezone
from decimal import Decimal, InvalidOperation
from math import isfinite

from geopy.geocoders import Nominatim
from geopy.exc import GeocoderServiceError, GeocoderTimedOut

import excel_store as db

geolocalizador = Nominatim(
    user_agent="sistema_imobiliario_flask"
)

# ==========================================
# CONFIGURAÇÃO DO SISTEMA
# ==========================================

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "chave-temporaria-apenas-para-testes-locais"
)


# ==========================================
# FUNÇÕES AUXILIARES
# ==========================================

def dinheiro(valor):
    """Converte valores brasileiros para números."""

    try:
        if isinstance(valor, (int, float, Decimal)):
            return float(valor)

        valor = str(valor or "0").strip()
        valor = valor.replace("R$", "").replace(" ", "")

        if "," in valor:
            valor = valor.replace(".", "").replace(",", ".")

        return float(Decimal(valor))

    except (InvalidOperation, ValueError, TypeError):
        return 0.0



def data_iso(valor):
    """Converte datas do Excel ou formulários para YYYY-MM-DD."""

    if not valor:
        return ""

    if isinstance(valor, datetime):
        return valor.date().isoformat()

    if isinstance(valor, date):
        return valor.isoformat()

    texto = str(valor).strip()

    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(
                texto[:10], formato
            ).date().isoformat()
        except ValueError:
            continue

    return ""


def calcular_pascoa(ano):
    """Calcula a data do domingo de Páscoa."""

    a = ano % 19
    b = ano // 100
    c = ano % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451

    mes = (h + l - 7 * m + 114) // 31
    dia = ((h + l - 7 * m + 114) % 31) + 1

    return date(ano, mes, dia)


def feriados_nacionais(ano):
    """Retorna os feriados nacionais considerados pelo sistema."""

    feriados = {
        date(ano, 1, 1),
        date(ano, 4, 21),
        date(ano, 5, 1),
        date(ano, 9, 7),
        date(ano, 10, 12),
        date(ano, 11, 2),
        date(ano, 11, 15),
        date(ano, 11, 20),
        date(ano, 12, 25)
    }

    # Sexta-feira Santa.
    pascoa = calcular_pascoa(ano)
    feriados.add(pascoa - timedelta(days=2))

    return feriados


def calcular_prazo_fluxo(vencimento):
    """
    Calcula o prazo de encaminhamento:
    dois dias úteis antes do vencimento, às 09h.
    """

    vencimento = data_iso(vencimento)

    if not vencimento:
        return None

    data_vencimento = date.fromisoformat(vencimento)

    data_limite = data_vencimento
    dias_uteis = 0

    while dias_uteis < 2:

        data_limite -= timedelta(days=1)

        feriados = feriados_nacionais(data_limite.year)

        if (
            data_limite.weekday() < 5
            and data_limite not in feriados
        ):
            dias_uteis += 1

    horario_brasilia = timezone(timedelta(hours=-3))

    return datetime.combine(
        data_limite,
        time(9, 0),
        tzinfo=horario_brasilia
    )


def montar_alertas_fluxo():
    """Monta os avisos de prazo dos pagamentos não realizados."""

    pagamentos = db.ler_dados("Pagamentos")
    imoveis = db.ler_dados("Imoveis")

    imoveis_por_id = {
        str(imovel.get("id")): imovel
        for imovel in imoveis
    }

    horario_brasilia = timezone(timedelta(hours=-3))
    agora = datetime.now(horario_brasilia)

    alertas = []

    for pagamento in pagamentos:

        # Pagamentos realizados não precisam de aviso.
        if data_iso(pagamento.get("data_pagamento")):
            continue

        vencimento = data_iso(
            pagamento.get("vencimento")
            or pagamento.get("data")
        )

        if not vencimento:
            continue

        prazo = calcular_prazo_fluxo(vencimento)

        if not prazo:
            continue

        imovel = imoveis_por_id.get(
            str(pagamento.get("imovel_id")),
            {}
        )

        if agora >= prazo:
            situacao = "Prazo encerrado"
        else:
            situacao = "Dentro do prazo"

        alertas.append({
            "descricao": pagamento.get("descricao") or "Título sem descrição",
            "imovel": imovel.get("nome", "Imóvel não identificado"),
            "vencimento": datetime.strptime(
                vencimento, "%Y-%m-%d"
            ).strftime("%d/%m/%Y"),
            "prazo": prazo.strftime("%d/%m/%Y às %Hh"),
            "situacao": situacao,
            "valor": dinheiro(pagamento.get("valor")),
            "prazo_ordenacao": prazo
        })

    # Mostra primeiro os prazos mais próximos.
    alertas.sort(key=lambda item: item["prazo_ordenacao"])

    return alertas


def competencia_valida(valor):
    """Valida competência no formato YYYY-MM."""

    try:
        datetime.strptime(str(valor), "%Y-%m")
        return True
    except (ValueError, TypeError):
        return False


def esta_agendado(valor):
    """Interpreta o campo Agendado vindo do Excel."""

    return str(valor).strip().lower() in (
        "true", "1", "sim", "s", "yes"
    )


def calcular_status(pagamento):
    """
    Regras:
    1. Com data de pagamento: Pago.
    2. Sem pagamento e vencimento passado: Atrasado.
    3. Com confirmação de agendamento: Agendado.
    4. Nos demais casos: Pendente.
    """

    pagamento_realizado = data_iso(
        pagamento.get("data_pagamento")
    )

    if pagamento_realizado:
        return "Pago"

    vencimento = data_iso(
        pagamento.get("vencimento")
        or pagamento.get("data")
    )

    if vencimento:
        data_vencimento = datetime.strptime(
            vencimento, "%Y-%m-%d"
        ).date()

        if data_vencimento < date.today():
            return "Atrasado"

    if esta_agendado(pagamento.get("agendado")):
        return "Agendado"

    return "Pendente"


def registro_visual(registro):
    """Cria nomes de campos compatíveis com os templates."""

    dados = registro.copy()


    equivalencias = {
        "ID": "id",
        "Codigo": "codigo",
        "Nome": "nome",
        "Tipo": "tipo",
        "Endereco": "endereco",
        "Cidade": "cidade",
        "Estado": "estado",
        "CEP": "cep",
        "Latitude": "latitude",
        "Longitude": "longitude",
        "Proprietario": "proprietario",
        "Email_Proprietario": "email_proprietario",
        "Status": "status",
        "Observacoes": "observacoes",
        "Descricao": "descricao",
        "Imovel_ID": "imovel_id",
        "Beneficiario": "beneficiario",
        "CPF_CNPJ": "cpf_cnpj",
        "Banco": "banco",
        "Agencia": "agencia",
        "Conta": "conta",
        "Valor": "valor",
        "Vencimento": "vencimento",
        "Data_Pagamento": "data_pagamento",
        "Competencia": "competencia",
        "Agendado": "agendado",
        "Data": "data",
        "CNPJ": "cnpj",
        "Responsavel": "responsavel",
        "Telefone": "telefone",
        "Email": "email",
        "Franquia_ID": "franquia_id",
        "Data_Vinculo": "data_vinculo"
    }


    for maiusculo, minusculo in equivalencias.items():
        dados[maiusculo] = dados.get(minusculo, "")

    return dados


def localizar_coordenadas(dados, anterior=None):

    latitude = dados.get("latitude")
    longitude = dados.get("longitude")

    if latitude and longitude:

        try:
            latitude = float(str(latitude).replace(",", "."))
            longitude = float(str(longitude).replace(",", "."))

            if (
                isfinite(latitude)
                and isfinite(longitude)
                and -90 <= latitude <= 90
                and -180 <= longitude <= 180
                and (latitude != 0 or longitude != 0)
            ):
                dados["latitude"] = latitude
                dados["longitude"] = longitude
                return True

        except (ValueError, TypeError):
            pass

    endereco = ", ".join(
        str(dados.get(campo, "")).strip()
        for campo in ["endereco", "cidade", "estado", "cep"]
        if dados.get(campo)
    )

    if endereco:

        try:
            local = geolocalizador.geocode(
                endereco + ", Brasil",
                exactly_one=True,
                timeout=10
            )

            if local:
                dados["latitude"] = local.latitude
                dados["longitude"] = local.longitude
                return True

        except (GeocoderServiceError, GeocoderTimedOut):
            pass

    if anterior:
        dados["latitude"] = anterior.get("latitude", "")
        dados["longitude"] = anterior.get("longitude", "")
    else:
        dados["latitude"] = ""
        dados["longitude"] = ""

    return False


def obter_dados_imovel():

    return {
        "codigo": request.form.get("codigo", "").strip(),
        "nome": request.form.get("nome", "").strip(),
        "tipo": request.form.get("tipo", ""),
        "endereco": request.form.get("endereco", "").strip(),
        "cidade": request.form.get("cidade", "").strip(),
        "estado": request.form.get("estado", "").strip(),
        "cep": request.form.get("cep", "").strip(),
        "latitude": request.form.get("latitude", "").strip(),
        "longitude": request.form.get("longitude", "").strip(),
        "proprietario": request.form.get("proprietario", ""),
        "email_proprietario": request.form.get("email_proprietario", "").strip(),
        "status": request.form.get("status", "Ativo"),
        "observacoes": request.form.get("observacoes", ""),
        "descricao": request.form.get("descricao", "")
    }


def obter_dados_pagamento(anterior=None):
    """Lê os dados do formulário sem permitir status manual."""

    vencimento = request.form.get("vencimento", "").strip()

    # Compatibilidade temporária com o formulário antigo.
    if not vencimento:
        vencimento = request.form.get("data", "").strip()

    competencia = request.form.get("competencia", "").strip()

    dados = {
        "imovel_id": request.form.get("imovel_id", "").strip(),
        "franquia_id": request.form.get("franquia_id", "").strip(),
        "descricao": request.form.get("descricao", "").strip(),
        "tipo": request.form.get("tipo", "despesa").strip().lower(),
        "beneficiario": request.form.get("beneficiario", "").strip(),
        "cpf_cnpj": request.form.get("cpf_cnpj", "").strip(),
        "banco": request.form.get("banco", "").strip(),
        "agencia": request.form.get("agencia", "").strip(),
        "conta": request.form.get("conta", "").strip(),
        "valor": dinheiro(request.form.get("valor")),
        "vencimento": vencimento,
        "competencia": competencia,
        "data_pagamento": (
            anterior.get("data_pagamento", "")
            if anterior else ""
        ),
        "agendado": (
            anterior.get("agendado", False)
            if anterior else False
        ),
        "observacoes": request.form.get("observacoes", "").strip()
    }

    return dados

def listar_franquias_disponiveis():
    """Retorna as franquias ativas e seus respectivos imóveis vinculados."""

    franquias = db.ler_dados("Franquias")
    vinculos = db.ler_dados("Imovel_Franquia")

    resultado = []

    franquias_por_id = {
        str(f.get("id")): f
        for f in franquias
        if str(f.get("status", "Ativo")).strip().lower() == "ativo"
    }

    for vinculo in vinculos:

        if str(vinculo.get("status", "Ativo")).strip().lower() != "ativo":
            continue

        franquia_id = str(vinculo.get("franquia_id", ""))
        franquia = franquias_por_id.get(franquia_id)

        if not franquia:
            continue

        resultado.append({
            "id": franquia.get("id"),
            "nome": franquia.get("nome", ""),
            "imovel_id": vinculo.get("imovel_id")
        })

    return resultado


def franquia_valida_para_imovel(franquia_id, imovel_id):
    """Confere se a franquia está ativa e vinculada ao imóvel informado."""

    if not franquia_id:
        return True

    franquias_disponiveis = listar_franquias_disponiveis()

    return any(
        str(f.get("id")) == str(franquia_id)
        and str(f.get("imovel_id")) == str(imovel_id)
        for f in franquias_disponiveis
    )

def obter_imovel_valido(identificador):

    imovel = db.buscar_por_id("Imoveis", identificador)

    if not imovel:
        abort(404)

    return imovel


def obter_pagamento_valido(identificador):

    pagamento = db.buscar_por_id("Pagamentos", identificador)

    if not pagamento:
        abort(404)

    return pagamento


def preparar_pagamentos(registros, nomes):
    """Adiciona nome do imóvel e status calculado aos lançamentos."""

    resultado = []

    for original in registros:

        pagamento = original.copy()

        pagamento["nome_imovel"] = nomes.get(
            str(pagamento.get("imovel_id")),
            "Não identificado"
        )

        pagamento["vencimento"] = data_iso(
            pagamento.get("vencimento") or pagamento.get("data")
        )

        pagamento["data_pagamento"] = data_iso(
            pagamento.get("data_pagamento")
        )

        pagamento["status"] = calcular_status(pagamento)

        resultado.append(registro_visual(pagamento))

    return resultado


# ==========================================
# FORMATAÇÃO MONETÁRIA
# ==========================================

@app.template_filter("moeda")
def formatar_moeda(valor):

    numero = dinheiro(valor)

    texto = f"{numero:,.2f}"

    texto = (
        texto
        .replace(",", "X")
        .replace(".", ",")
        .replace("X", ".")
    )

    return f"R$ {texto}"


# ==========================================
# DASHBOARD
# ==========================================

def calcular_dashboard():

    imoveis = db.ler_dados("Imoveis")
    registros = db.ler_dados("Pagamentos")

    pagamentos = [
        dict(p, status=calcular_status(p))
        for p in registros
    ]

    receitas = sum(
        dinheiro(p.get("valor"))
        for p in pagamentos
        if str(p.get("tipo", "")).lower() == "receita"
        and p["status"] == "Pago"
    )

    despesas = sum(
        dinheiro(p.get("valor"))
        for p in pagamentos
        if str(p.get("tipo", "")).lower() == "despesa"
        and p["status"] == "Pago"
    )

    pendentes = [
        p for p in pagamentos
        if p["status"] == "Pendente"
    ]

    agendados = [
        p for p in pagamentos
        if p["status"] == "Agendado"
    ]

    atrasados = [
        p for p in pagamentos
        if p["status"] == "Atrasado"
    ]

    total_pendente = sum(
        dinheiro(p.get("valor")) for p in pendentes
    )

    total_agendado = sum(
        dinheiro(p.get("valor")) for p in agendados
    )

    total_atrasado = sum(
        dinheiro(p.get("valor")) for p in atrasados
    )

    return {
        "total_imoveis": len(imoveis),
        "total_recebido": receitas,
        "total_pendente": total_pendente,
        "total_agendado": total_agendado,
        "total_atrasado": total_atrasado,
        "receitas": receitas,
        "despesas": despesas,
        "saldo": receitas - despesas,
        "pendentes": len(pendentes),
        "agendados": len(agendados),
        "atrasados": len(atrasados)
    }


# ==========================================
# PÁGINA INICIAL
# ==========================================


@app.route("/")
def inicio():

    indicadores = calcular_dashboard()

    imoveis = [
        registro_visual(i)
        for i in db.ler_dados("Imoveis")
    ]

    # Calcula os avisos dos prazos de encaminhamento.
    alertas_fluxo = montar_alertas_fluxo()

    return render_template(
        "index.html",
        indicadores=indicadores,
        total_imoveis=indicadores["total_imoveis"],
        total_recebido=indicadores["total_recebido"],
        total_pendente=indicadores["total_pendente"],
        imoveis=imoveis,
        alertas_fluxo=alertas_fluxo
    )

# ==========================================
# SOLICITAR BOLETO OU RECIBO
# ==========================================


@app.route("/solicitar-boleto-recibo", methods=["GET", "POST"])
def solicitar_boleto_recibo():

    imoveis = db.ler_dados("Imoveis")

    destinatarios = []

    for imovel in imoveis:

        email = str(
            imovel.get("email_proprietario", "")
        ).strip()

        if not email:
            continue

        destinatarios.append({
            "id": imovel.get("id"),
            "nome": imovel.get("nome", ""),
            "proprietario": imovel.get("proprietario", ""),
            "email": email
        })

    if request.method == "POST":

        ids_selecionados = request.form.getlist("destinatarios")

        tipo = request.form.get("tipo_solicitacao", "")
        assunto = request.form.get("assunto", "").strip()
        mensagem = request.form.get("mensagem", "").strip()

        if not ids_selecionados:
            flash("Selecione pelo menos um proprietário.", "erro")

        elif tipo not in ("boleto", "recibo"):
            flash("Selecione um tipo de solicitação válido.", "erro")

        elif not assunto or not mensagem:
            flash("Preencha o assunto e a mensagem.", "erro")

        else:

            selecionados = [
                destinatario
                for destinatario in destinatarios
                if str(destinatario["id"]) in ids_selecionados
            ]

            if not selecionados:
                flash("Nenhum destinatário válido foi selecionado.", "erro")

            else:

                print("\n" + "=" * 60)
                print("SIMULAÇÃO DE ENVIO DE E-MAIL")
                print("=" * 60)

                for destinatario in selecionados:

                    print("\nDESTINATÁRIO:")
                    print(destinatario["proprietario"])
                    print(destinatario["email"])

                    print("\nIMÓVEL:")
                    print(destinatario["nome"])

                    print("\nASSUNTO:")
                    print(assunto)

                    print("\nMENSAGEM:")
                    print(mensagem)

                    print("-" * 60)

                flash(
                    f"Simulação concluída! {len(selecionados)} "
                    "solicitação(ões) preparada(s). Nenhum e-mail real foi enviado.",
                    "sucesso"
                )

        return redirect(url_for("solicitar_boleto_recibo"))

    return render_template(
        "solicitar_boleto_recibo.html",
        destinatarios=destinatarios
    )


# ==========================================
# LISTAGEM DE IMÓVEIS
# ==========================================

@app.route("/imoveis")
def listar_imoveis():

    registros = [
        registro_visual(i)
        for i in db.ler_dados("Imoveis")
    ]

    return render_template(
        "imoveis.html",
        imoveis=registros
    )


# ==========================================
# CADASTRAR IMÓVEL
# ==========================================

@app.route("/imoveis/novo", methods=["GET", "POST"])
def novo_imovel():

    if request.method == "POST":

        dados = obter_dados_imovel()

        if not dados["nome"]:
            flash("Informe o nome do imóvel.", "erro")

            return render_template(
                "form_imovel.html",
                imovel=registro_visual(dados)
            )

        localizado = localizar_coordenadas(dados)

        db.inserir("Imoveis", dados)

        if localizado:
            flash("Imóvel cadastrado e localizado no mapa!", "sucesso")
        else:
            flash("Imóvel cadastrado. Não foi possível localizar o endereço.", "erro")

        return redirect(url_for("listar_imoveis"))

    return render_template(
        "form_imovel.html",
        imovel=registro_visual({})
    )


# ==========================================
# EDITAR IMÓVEL
# ==========================================

@app.route("/imoveis/editar/<id>", methods=["GET", "POST"])
def editar_imovel(id):

    imovel = obter_imovel_valido(id)

    if request.method == "POST":

        dados = obter_dados_imovel()

        if not dados["nome"]:
            flash("Informe o nome do imóvel.", "erro")

            return render_template(
                "form_imovel.html",
                imovel=registro_visual(dados)
            )

        localizado = localizar_coordenadas(
            dados,
            anterior=imovel
        )

        atualizado = db.atualizar(
            "Imoveis",
            id,
            dados
        )

        if atualizado:
            flash("Imóvel atualizado com sucesso!", "sucesso")
        else:
            flash("Não foi possível atualizar o imóvel.", "erro")

        return redirect(url_for("listar_imoveis"))

    return render_template(
        "form_imovel.html",
        imovel=registro_visual(imovel)
    )


# ==========================================
# EXCLUIR IMÓVEL
# ==========================================

@app.route("/imoveis/excluir/<id>", methods=["POST"])
def excluir_imovel(id):

    obter_imovel_valido(id)

    pagamentos = db.ler_dados("Pagamentos")

    possui_pagamentos = any(
        str(p.get("imovel_id")) == str(id)
        for p in pagamentos
    )

    if possui_pagamentos:
        flash(
            "Este imóvel possui lançamentos financeiros. "
            "Exclua ou transfira esses lançamentos antes.",
            "erro"
        )
        return redirect(url_for("listar_imoveis"))

    if db.excluir("Imoveis", id):
        flash("Imóvel excluído com sucesso!", "sucesso")
    else:
        flash("Não foi possível excluir o imóvel.", "erro")

    return redirect(url_for("listar_imoveis"))


# ==========================================
# LISTAGEM DE PAGAMENTOS E FILTROS
# ==========================================

@app.route("/pagamentos")
def listar_pagamentos():

    registros = db.ler_dados("Pagamentos")
    imoveis = db.ler_dados("Imoveis")

    nomes = {
        str(i.get("id")): i.get("nome", "")
        for i in imoveis
    }

    pagamentos = preparar_pagamentos(registros, nomes)

    filtro_imovel = request.args.get("imovel_id", "").strip()
    filtro_competencia = request.args.get("competencia", "").strip()

    if filtro_imovel:
        pagamentos = [
            p for p in pagamentos
            if str(p.get("Imovel_ID")) == filtro_imovel
        ]

    if filtro_competencia:
        pagamentos = [
            p for p in pagamentos
            if str(p.get("Competencia", "")) == filtro_competencia
        ]

    total_recebido = sum(
        dinheiro(p.get("Valor"))
        for p in pagamentos
        if p.get("Status") == "Pago"
        and str(p.get("Tipo", "")).lower() == "receita"
    )

    total_pendente = sum(
        dinheiro(p.get("Valor"))
        for p in pagamentos
        if p.get("Status") == "Pendente"
    )

    return render_template(
        "pagamentos.html",
        pagamentos=pagamentos,
        imoveis=[registro_visual(i) for i in imoveis],
        total_recebido=total_recebido,
        total_pendente=total_pendente,
        filtro_imovel=filtro_imovel,
        filtro_competencia=filtro_competencia
    )


# ==========================================
# PAGAMENTOS REALIZADOS
# ==========================================

@app.route("/pagamentos/realizados")
def pagamentos_realizados():

    registros = db.ler_dados("Pagamentos")
    imoveis = db.ler_dados("Imoveis")

    nomes = {
        str(i.get("id")): i.get("nome", "")
        for i in imoveis
    }

    pagamentos = preparar_pagamentos(registros, nomes)

    competencia = request.args.get("competencia", "").strip()
    imovel_id = request.args.get("imovel_id", "").strip()

    pagamentos = [
        p for p in pagamentos
        if p.get("Status") == "Pago"
    ]

    if competencia:
        pagamentos = [
            p for p in pagamentos
            if str(p.get("Competencia", "")) == competencia
        ]

    if imovel_id:
        pagamentos = [
            p for p in pagamentos
            if str(p.get("Imovel_ID")) == imovel_id
        ]

    total_realizado = sum(
        dinheiro(p.get("Valor"))
        for p in pagamentos
    )

    return render_template(
        "pagamentos.html",
        pagamentos=pagamentos,
        imoveis=[registro_visual(i) for i in imoveis],
        total_recebido=total_realizado,
        total_pendente=0,
        total_realizado=total_realizado,
        filtro_imovel=imovel_id,
        filtro_competencia=competencia,
        somente_realizados=True
    )


# ==========================================
# CADASTRAR PAGAMENTO
# ==========================================

@app.route("/pagamentos/novo", methods=["GET", "POST"])
def novo_pagamento():

    imoveis = [
        registro_visual(i)
        for i in db.ler_dados("Imoveis")
    ]

    franquias = listar_franquias_disponiveis()

    if request.method == "POST":

        dados = obter_dados_pagamento()

        if not dados["imovel_id"] or not db.buscar_por_id(
            "Imoveis", dados["imovel_id"]
        ):
            flash("Selecione um imóvel válido.", "erro")

            return render_template(
                "form_pagamento.html",
                imoveis=imoveis,
                franquias=franquias,
                pagamento=registro_visual(dados)
            )

        if not franquia_valida_para_imovel(
            dados["franquia_id"],
            dados["imovel_id"]
        ):
            flash(
                "A franquia selecionada não está vinculada a este imóvel.",
                "erro"
            )

            return render_template(
                "form_pagamento.html",
                imoveis=imoveis,
                franquias=franquias,
                pagamento=registro_visual(dados)
            )

        if not dados["descricao"] or dados["valor"] <= 0:
            flash("Informe a descrição e um valor válido.", "erro")

            return render_template(
                "form_pagamento.html",
                imoveis=imoveis,
                franquias=franquias,
                pagamento=registro_visual(dados)
            )

        if not dados["vencimento"]:
            flash("Informe a data de vencimento.", "erro")

            return render_template(
                "form_pagamento.html",
                imoveis=imoveis,
                franquias=franquias,
                pagamento=registro_visual(dados)
            )

        if not competencia_valida(dados["competencia"]):
            flash("Informe uma competência válida (mês e ano).", "erro")

            return render_template(
                "form_pagamento.html",
                imoveis=imoveis,
                franquias=franquias,
                pagamento=registro_visual(dados)
            )

        dados["status"] = calcular_status(dados)

        db.inserir("Pagamentos", dados)

        flash("Lançamento registrado com sucesso!", "sucesso")

        return redirect(url_for("listar_pagamentos"))

    return render_template(
        "form_pagamento.html",
        imoveis=imoveis,
        franquias=franquias,
        pagamento=registro_visual({})
    )


# ==========================================
# EDITAR PAGAMENTO
# ==========================================

@app.route("/pagamentos/editar/<id>", methods=["GET", "POST"])
def editar_pagamento(id):

    pagamento = obter_pagamento_valido(id)

    imoveis = [
        registro_visual(i)
        for i in db.ler_dados("Imoveis")
    ]

    franquias = listar_franquias_disponiveis()

    if request.method == "POST":

        dados = obter_dados_pagamento(anterior=pagamento)

        if not dados["imovel_id"] or not db.buscar_por_id(
            "Imoveis", dados["imovel_id"]
        ):
            flash("Selecione um imóvel válido.", "erro")

            return render_template(
                "form_pagamento.html",
                imoveis=imoveis,
                franquias=franquias,
                pagamento=registro_visual(dados)
            )

        if not franquia_valida_para_imovel(
            dados["franquia_id"],
            dados["imovel_id"]
        ):
            flash(
                "A franquia selecionada não está vinculada a este imóvel.",
                "erro"
            )

            return render_template(
                "form_pagamento.html",
                imoveis=imoveis,
                franquias=franquias,
                pagamento=registro_visual(dados)
            )

        if not dados["descricao"] or dados["valor"] <= 0:
            flash("Informe a descrição e um valor válido.", "erro")

            return render_template(
                "form_pagamento.html",
                imoveis=imoveis,
                franquias=franquias,
                pagamento=registro_visual(dados)
            )

        if not competencia_valida(dados["competencia"]):
            flash("Informe uma competência válida (mês e ano).", "erro")

            return render_template(
                "form_pagamento.html",
                imoveis=imoveis,
                franquias=franquias,
                pagamento=registro_visual(dados)
            )

        dados["status"] = calcular_status(dados)

        atualizado = db.atualizar(
            "Pagamentos",
            id,
            dados
        )

        if atualizado:
            flash("Lançamento atualizado com sucesso!", "sucesso")
        else:
            flash("Não foi possível atualizar o lançamento.", "erro")

        return redirect(url_for("listar_pagamentos"))

    return render_template(
        "form_pagamento.html",
        imoveis=imoveis,
        franquias=franquias,
        pagamento=registro_visual(pagamento)
    )


# ==========================================
# CONFIRMAR AGENDAMENTO
# ==========================================

@app.route("/pagamentos/agendar/<id>", methods=["POST"])
def agendar_pagamento(id):

    pagamento = obter_pagamento_valido(id)

    if data_iso(pagamento.get("data_pagamento")):
        flash("Este pagamento já foi realizado.", "erro")
        return redirect(url_for("listar_pagamentos"))

    pagamento["agendado"] = True
    pagamento["status"] = calcular_status(pagamento)

    db.atualizar(
        "Pagamentos",
        id,
        {
            "agendado": True,
            "status": pagamento["status"]
        }
    )

    flash("Agendamento confirmado!", "sucesso")

    return redirect(
        url_for(
            "listar_pagamentos",
            imovel_id=request.args.get("imovel_id", ""),
            competencia=request.args.get("competencia", "")
        )
    )


# ==========================================
# CONFIRMAR PAGAMENTO REALIZADO
# ==========================================

@app.route("/pagamentos/marcar-pago/<id>", methods=["POST"])
def marcar_pagamento_pago(id):

    pagamento = obter_pagamento_valido(id)

    data_pagamento = request.form.get(
        "data_pagamento", ""
    ).strip()

    if not data_pagamento:
        data_pagamento = date.today().isoformat()

    data_confirmada = data_iso(data_pagamento)

    if not data_confirmada:
        flash("Informe uma data de pagamento válida.", "erro")
        return redirect(url_for("listar_pagamentos"))

    db.atualizar(
        "Pagamentos",
        id,
        {
            "data_pagamento": data_confirmada,
            "status": "Pago"
        }
    )

    flash("Pagamento confirmado como realizado!", "sucesso")

    return redirect(
        url_for(
            "listar_pagamentos",
            imovel_id=request.args.get("imovel_id", ""),
            competencia=request.args.get("competencia", "")
        )
    )


# ==========================================
# EXCLUIR PAGAMENTO
# ==========================================

@app.route("/pagamentos/excluir/<id>", methods=["POST"])
def excluir_pagamento(id):

    obter_pagamento_valido(id)

    if db.excluir("Pagamentos", id):
        flash("Lançamento excluído com sucesso!", "sucesso")
    else:
        flash("Não foi possível excluir o lançamento.", "erro")

    return redirect(url_for("listar_pagamentos"))


# ==========================================
# MAPA DOS IMÓVEIS
# ==========================================


@app.route("/mapa")
def mapa():

    # Carrega os dados do sistema.
    imoveis = db.ler_dados("Imoveis")
    franquias = db.ler_dados("Franquias")
    vinculos = db.ler_dados("Imovel_Franquia")
    pagamentos = db.ler_dados("Pagamentos")

    pontos = []
    franquias_pontos = []

    # Identifica as combinações de franquia e imóvel
    # que possuem pelo menos um pagamento associado.
    franquias_com_pagamentos = {
        (
            str(p.get("franquia_id")).strip(),
            str(p.get("imovel_id")).strip()
        )
        for p in pagamentos
        if str(p.get("franquia_id") or "").strip()
        and str(p.get("imovel_id") or "").strip()
    }

    # Organiza os imóveis pelo ID.
    imoveis_por_id = {
        str(imovel.get("id")): imovel
        for imovel in imoveis
    }

    # Organiza as franquias ativas pelo ID.
    franquias_por_id = {
        str(franquia.get("id")): franquia
        for franquia in franquias
        if str(franquia.get("status", "Ativo")).strip().lower() == "ativo"
    }

    # ==========================================
    # MARCADORES DOS IMÓVEIS
    # ==========================================

    for imovel in imoveis:

        try:
            latitude = float(
                str(imovel.get("latitude") or "0").replace(",", ".")
            )

            longitude = float(
                str(imovel.get("longitude") or "0").replace(",", ".")
            )

            if (
                isfinite(latitude)
                and isfinite(longitude)
                and -90 <= latitude <= 90
                and -180 <= longitude <= 180
                and (latitude != 0 or longitude != 0)
            ):

                ponto = {
                    "nome": imovel.get("nome", ""),
                    "codigo": imovel.get("codigo", ""),
                    "endereco": imovel.get("endereco", ""),
                    "cidade": imovel.get("cidade", ""),
                    "estado": imovel.get("estado", ""),
                    "status": imovel.get("status", ""),
                    "latitude": latitude,
                    "longitude": longitude
                }

                pontos.append(registro_visual(ponto))

        except (ValueError, TypeError):
            continue

    # ==========================================
    # MARCADORES DAS FRANQUIAS
    # ==========================================

    for vinculo in vinculos:

        # Considera somente vínculos ativos.
        if str(vinculo.get("status", "Ativo")).strip().lower() != "ativo":
            continue

        # Identifica a franquia e o imóvel.
        franquia_id = str(vinculo.get("franquia_id")).strip()
        imovel_id = str(vinculo.get("imovel_id")).strip()

        franquia = franquias_por_id.get(franquia_id)
        imovel = imoveis_por_id.get(imovel_id)

        if not franquia or not imovel:
            continue

        # Só exibe a casinha quando existe pagamento
        # associado àquela franquia e àquele imóvel.
        chave = (franquia_id, imovel_id)

        if chave not in franquias_com_pagamentos:
            continue

        try:
            latitude = float(
                str(imovel.get("latitude") or "0").replace(",", ".")
            )

            longitude = float(
                str(imovel.get("longitude") or "0").replace(",", ".")
            )

            if (
                not isfinite(latitude)
                or not isfinite(longitude)
                or not -90 <= latitude <= 90
                or not -180 <= longitude <= 180
                or (latitude == 0 and longitude == 0)
            ):
                continue

            franquias_pontos.append({
                "id": franquia.get("id"),
                "nome": franquia.get("nome", ""),
                "cnpj": franquia.get("cnpj", ""),
                "responsavel": franquia.get("responsavel", ""),
                "imovel_id": imovel.get("id"),
                "imovel_nome": imovel.get("nome", ""),
                "latitude": latitude,
                "longitude": longitude
            })

        except (ValueError, TypeError):
            continue

    return render_template(
        "mapa.html",
        pontos=pontos,
        franquias_pontos=franquias_pontos
    )


# ==========================================
# BACKUP
# ==========================================

@app.route("/backup", methods=["POST"])
def backup():

    try:
        destino = db.criar_backup()

        flash(
            f"Backup criado com sucesso: {destino.name}",
            "sucesso"
        )

    except Exception as erro:
        flash(
            f"Não foi possível criar o backup: {erro}",
            "erro"
        )

    return redirect(url_for("inicio"))


# ==========================================
# MÓDULO DE FRANQUIAS
# ==========================================

def obter_franquia_valida(identificador):

    franquia = db.buscar_por_id("Franquias", identificador)

    if not franquia:
        abort(404)

    return franquia

@app.route("/api/franquias/<id>/pagamentos")
def consultar_pagamentos_franquia(id):

    # Confirma que a franquia existe.
    franquia = obter_franquia_valida(id)

    # Recebe os filtros enviados pelo navegador.
    competencia = request.args.get("competencia", "").strip()
    imovel_id = request.args.get("imovel_id", "").strip()

    # Carrega os dados necessários.
    pagamentos = db.ler_dados("Pagamentos")
    imoveis = db.ler_dados("Imoveis")

    # Organiza os imóveis pelo ID.
    imoveis_por_id = {
        str(imovel.get("id")): imovel
        for imovel in imoveis
    }

    resultado = []

    for pagamento in pagamentos:

        # Considera somente os pagamentos desta franquia.
        if str(pagamento.get("franquia_id")) != str(id):
            continue

        # Filtra por competência, quando informada.
        if competencia and str(pagamento.get("competencia", "")) != competencia:
            continue

        # Filtra por imóvel, quando informado.
        if imovel_id and str(pagamento.get("imovel_id")) != imovel_id:
            continue

        imovel = imoveis_por_id.get(
            str(pagamento.get("imovel_id")),
            {}
        )

        resultado.append({
            "id": pagamento.get("id"),
            "imovel_id": pagamento.get("imovel_id"),
            "imovel_nome": imovel.get("nome", "Não identificado"),
            "descricao": pagamento.get("descricao", ""),
            "tipo": pagamento.get("tipo", ""),
            "beneficiario": pagamento.get("beneficiario", ""),
            "valor": dinheiro(pagamento.get("valor")),
            "competencia": pagamento.get("competencia", ""),
            "vencimento": data_iso(pagamento.get("vencimento")),
            "data_pagamento": data_iso(pagamento.get("data_pagamento")),
            "status": calcular_status(pagamento)
        })

    return jsonify({
        "franquia": {
            "id": franquia.get("id"),
            "nome": franquia.get("nome", ""),
            "cnpj": franquia.get("cnpj", ""),
            "responsavel": franquia.get("responsavel", "")
        },
        "pagamentos": resultado
    })

def obter_dados_franquia():

    return {
        "nome": request.form.get("nome", "").strip(),
        "cnpj": request.form.get("cnpj", "").strip(),
        "responsavel": request.form.get("responsavel", "").strip(),
        "status": request.form.get("status", "Ativo").strip()
    }



# ==========================================
# LISTAR FRANQUIAS
# ==========================================

@app.route("/franquias")
def listar_franquias():

    franquias = db.ler_dados("Franquias")
    vinculos = db.ler_dados("Imovel_Franquia")

    for franquia in franquias:

        franquia["total_imoveis"] = len({
            str(v.get("imovel_id"))
            for v in vinculos
            if str(v.get("franquia_id")) == str(franquia.get("id"))
            and str(v.get("status", "Ativo")).lower() == "ativo"
        })

    return render_template(
        "franquias.html",
        franquias=[registro_visual(f) for f in franquias]
    )


# ==========================================
# CADASTRAR FRANQUIA
# ==========================================

@app.route("/franquias/novo", methods=["GET", "POST"])

def nova_franquia():

    imoveis = db.ler_dados("Imoveis")

    if request.method == "POST":

        dados = obter_dados_franquia()
        imovel_id = request.form.get("imovel_id", "").strip()

        if not dados["nome"]:
            flash("Informe o nome da franquia.", "erro")

        elif not dados["cnpj"]:
            flash("Informe o CNPJ da franquia.", "erro")

        elif not dados["responsavel"]:
            flash("Informe o nome do franqueado.", "erro")

        elif not imovel_id or not db.buscar_por_id("Imoveis", imovel_id):
            flash("Selecione um imóvel válido.", "erro")

        else:

            franquia_id = db.inserir("Franquias", dados)

            db.inserir(
                "Imovel_Franquia",
                {
                    "imovel_id": int(imovel_id),
                    "franquia_id": franquia_id,
                    "data_vinculo": date.today().isoformat(),
                    "status": "Ativo",
                    "observacoes": ""
                }
            )

            flash(
                "Franquia cadastrada e vinculada ao imóvel com sucesso!",
                "sucesso"
            )

            return redirect(url_for("listar_franquias"))

        return render_template(
            "form_franquia.html",
            franquia=registro_visual(dados),
            imoveis=imoveis
        )

    return render_template(
        "form_franquia.html",
        franquia=registro_visual({}),
        imoveis=imoveis
    )



# ==========================================
# EDITAR FRANQUIA
# ==========================================


@app.route("/franquias/editar/<id>", methods=["GET", "POST"])
def editar_franquia(id):

    franquia = obter_franquia_valida(id)

    if request.method == "POST":

        dados = obter_dados_franquia()

        if not dados["nome"]:
            flash("Informe o nome da franquia.", "erro")

        elif not dados["cnpj"]:
            flash("Informe o CNPJ da franquia.", "erro")

        elif not dados["responsavel"]:
            flash("Informe o nome do franqueado.", "erro")

        else:

            if db.atualizar("Franquias", id, dados):

                flash(
                    "Franquia atualizada com sucesso!",
                    "sucesso"
                )

            else:

                flash(
                    "Não foi possível atualizar a franquia.",
                    "erro"
                )

            return redirect(url_for("listar_franquias"))

        dados["id"] = id

        return render_template(
            "form_franquia.html",
            franquia=registro_visual(dados)
        )

    return render_template(
        "form_franquia.html",
        franquia=registro_visual(franquia)
    )



# ==========================================
# EXCLUIR FRANQUIA
# ==========================================

@app.route("/franquias/excluir/<id>", methods=["POST"])
def excluir_franquia(id):

    obter_franquia_valida(id)

    vinculos = db.ler_dados("Imovel_Franquia")
    pagamentos = db.ler_dados("Pagamentos")

    possui_vinculos = any(
        str(v.get("franquia_id")) == str(id)
        and str(v.get("status", "Ativo")).lower() == "ativo"
        for v in vinculos
    )

    possui_pagamentos = any(
        str(p.get("franquia_id", "")) == str(id)
        for p in pagamentos
    )

    if possui_vinculos or possui_pagamentos:

        flash(
            "Esta franquia possui imóveis vinculados ou pagamentos "
            "associados. Desative-a em vez de excluí-la.",
            "erro"
        )

        return redirect(url_for("listar_franquias"))

    if db.excluir("Franquias", id):

        flash("Franquia excluída com sucesso!", "sucesso")

    else:

        flash("Não foi possível excluir a franquia.", "erro")

    return redirect(url_for("listar_franquias"))


# ==========================================
# VINCULAR VÁRIAS FRANQUIAS A UM IMÓVEL
# ==========================================

@app.route(
    "/imoveis/<id>/franquias",
    methods=["GET", "POST"]
)
def gerenciar_franquias_imovel(id):

    imovel = obter_imovel_valido(id)

    franquias = db.ler_dados("Franquias")
    vinculos = db.ler_dados("Imovel_Franquia")

    if request.method == "POST":

        selecionadas = set(
            request.form.getlist("franquias")
        )

        franquias_validas = {
            str(f.get("id"))
            for f in franquias
            if str(f.get("status", "Ativo")).lower() == "ativo"
        }

        if not selecionadas.issubset(franquias_validas):

            flash(
                "Uma ou mais franquias selecionadas não são válidas ou estão inativas.",
                "erro"
            )

            return redirect(
                url_for(
                    "gerenciar_franquias_imovel",
                    id=id
                )
            )

        for vinculo in vinculos:

            if str(vinculo.get("imovel_id")) != str(id):
                continue

            franquia_id = str(vinculo.get("franquia_id"))

            status_atual = str(
                vinculo.get("status", "Ativo")
            ).lower()

            if franquia_id in selecionadas:

                if status_atual != "ativo":

                    db.atualizar(
                        "Imovel_Franquia",
                        vinculo["id"],
                        {"status": "Ativo"}
                    )

            elif status_atual == "ativo":

                db.atualizar(
                    "Imovel_Franquia",
                    vinculo["id"],
                    {"status": "Inativo"}
                )

        ids_existentes = {
            str(v.get("franquia_id"))
            for v in vinculos
            if str(v.get("imovel_id")) == str(id)
        }

        for franquia_id in selecionadas:

            if franquia_id not in ids_existentes:

                db.inserir(
                    "Imovel_Franquia",
                    {
                        "imovel_id": int(id),
                        "franquia_id": int(franquia_id),
                        "data_vinculo": date.today().isoformat(),
                        "status": "Ativo",
                        "observacoes": ""
                    }
                )

        flash(
            "Vínculos das franquias atualizados com sucesso!",
            "sucesso"
        )

        return redirect(url_for("listar_imoveis"))

    vinculadas = {
        str(v.get("franquia_id"))
        for v in vinculos
        if str(v.get("imovel_id")) == str(id)
        and str(v.get("status", "Ativo")).lower() == "ativo"
    }

    return render_template(
        "vincular_franquias.html",
        imovel=registro_visual(imovel),
        franquias=[registro_visual(f) for f in franquias],
        vinculadas=vinculadas
    )

# ==========================================
# ALIASES PARA COMPATIBILIDADE
# ==========================================

app.add_url_rule(
    "/",
    endpoint="index",
    view_func=inicio
)


# ==========================================
# ERRO 404
# ==========================================

@app.errorhandler(404)
def pagina_nao_encontrada(error):

    return "Registro ou página não encontrado.", 404


# ==========================================
# INICIALIZAÇÃO
# ==========================================

# Inicializa a planilha ao carregar a aplicação
db.abrir_planilha()


# ==========================================
# INICIALIZAÇÃO LOCAL
# ==========================================

if __name__ == "__main__":

    print("=" * 45)
    print("       CONTROLE IMOBILIÁRIO")
    print("=" * 45)
    print("Sistema iniciado!")
    print("Endereço: http://127.0.0.1:5000")
    print("=" * 45)

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )