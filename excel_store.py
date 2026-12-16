from pathlib import Path
from datetime import datetime
from openpyxl import Workbook, load_workbook
import shutil


# =========================================================
# CONFIGURAÇÕES
# =========================================================

PASTA_BASE = Path(__file__).resolve().parent
PASTA_DADOS = PASTA_BASE / "dados"
ARQUIVO_EXCEL = PASTA_DADOS / "controle_imobiliario.xlsx"
PASTA_BACKUP = PASTA_DADOS / "backups"


# O campo Valor foi retirado do cadastro ativo de imóveis.
# Se existir na planilha antiga, será preservado como coluna legada
# para não apagar dados durante a migração.


ABAS = {

    "Imoveis": [
        "ID",
        "Codigo",
        "Nome",
        "Tipo",
        "Endereco",
        "Cidade",
        "Estado",
        "CEP",
        "Latitude",
        "Longitude",
        "Proprietario",
        "Email_Proprietario",
        "Status",
        "Observacoes",
        "Descricao",
    ],

    "Franquias": [
        "ID",
        "Nome",
        "CNPJ",
        "Responsavel",
        "Telefone",
        "Email",
        "Endereco",
        "Cidade",
        "Estado",
        "CEP",
        "Status",
        "Observacoes",
    ],

    "Imovel_Franquia": [
        "ID",
        "Imovel_ID",
        "Franquia_ID",
        "Data_Vinculo",
        "Status",
        "Observacoes",
    ],

    "Pagamentos": [
        "ID",
        "Imovel_ID",
        "Franquia_ID",
        "Descricao",
        "Tipo",
        "Beneficiario",
        "CPF_CNPJ",
        "Banco",
        "Agencia",
        "Conta",
        "Valor",
        "Competencia",
        "Vencimento",
        "Data_Pagamento",
        "Agendado",
        "Status",
        "Observacoes",
    ],

}



# =========================================================
# FUNÇÕES AUXILIARES
# =========================================================

def normalizar_nome(nome):
    """Normaliza o nome de uma coluna para comparação."""
    return str(nome or "").strip().lower()


def criar_backup_antes_migracao():
    """
    Cria uma cópia da planilha antes de acrescentar colunas.
    A planilha original nunca é sobrescrita pelo backup.
    """
    PASTA_BACKUP.mkdir(parents=True, exist_ok=True)

    horario = datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = PASTA_BACKUP / f"backup_antes_migracao_{horario}.xlsx"

    shutil.copy2(ARQUIVO_EXCEL, destino)
    return destino


def cabecalhos_planilha(ws):
    return [
        normalizar_nome(celula.value)
        for celula in ws[1]
    ]


# =========================================================
# CRIAR PASTAS E ESTRUTURA DA PLANILHA
# =========================================================

def criar_estrutura():
    PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    PASTA_BACKUP.mkdir(parents=True, exist_ok=True)

    
    if not ARQUIVO_EXCEL.exists():

        wb = Workbook()

        # Utiliza a primeira aba definida em ABAS.
        primeira_aba = list(ABAS.keys())[0]
        ws_inicial = wb.active
        ws_inicial.title = primeira_aba

        # Cria todas as abas e seus cabeçalhos.
        for nome_aba, colunas in ABAS.items():

            if nome_aba in wb.sheetnames:
                ws = wb[nome_aba]
            else:
                ws = wb.create_sheet(nome_aba)

            for indice, nome_coluna in enumerate(colunas, start=1):
                ws.cell(
                    row=1,
                    column=indice,
                    value=nome_coluna
                )

        wb.save(ARQUIVO_EXCEL)
        wb.close()

        return


    wb = load_workbook(ARQUIVO_EXCEL)

    try:
        precisa_backup = False

        # Primeiro verifica se haverá alguma alteração estrutural.
        for nome_aba, colunas in ABAS.items():
            if nome_aba not in wb.sheetnames:
                precisa_backup = True
                continue

            existentes = set(cabecalhos_planilha(wb[nome_aba]))
            if any(normalizar_nome(coluna) not in existentes for coluna in colunas):
                precisa_backup = True

        # Backup antes de qualquer alteração na planilha existente.
        if precisa_backup:
            criar_backup_antes_migracao()

        # Cria abas e acrescenta somente colunas ausentes.
        for nome_aba, colunas in ABAS.items():
            if nome_aba not in wb.sheetnames:
                ws = wb.create_sheet(nome_aba)
                for indice, nome_coluna in enumerate(colunas, start=1):
                    ws.cell(row=1, column=indice, value=nome_coluna)
                continue

            ws = wb[nome_aba]
            existentes = set(cabecalhos_planilha(ws))

            for nome_coluna in colunas:
                if normalizar_nome(nome_coluna) not in existentes:
                    nova_coluna = ws.max_column + 1
                    ws.cell(row=1, column=nova_coluna, value=nome_coluna)
                    existentes.add(normalizar_nome(nome_coluna))

        wb.save(ARQUIVO_EXCEL)

    finally:
        wb.close()


# =========================================================
# ABRIR PLANILHA
# =========================================================

def abrir_planilha():
    criar_estrutura()
    return load_workbook(ARQUIVO_EXCEL)


# =========================================================
# LER DADOS
# =========================================================

def ler_dados(nome_aba):
    wb = abrir_planilha()

    try:
        if nome_aba not in wb.sheetnames:
            raise ValueError(f"Aba '{nome_aba}' não encontrada.")

        ws = wb[nome_aba]
        cabecalhos = cabecalhos_planilha(ws)
        registros = []

        for linha in ws.iter_rows(min_row=2, values_only=True):
            if not any(valor is not None for valor in linha):
                continue

            registro = dict(zip(cabecalhos, linha))
            registros.append(registro)

        return registros

    finally:
        wb.close()


# =========================================================
# BUSCAR REGISTRO POR ID
# =========================================================

def buscar_por_id(nome_aba, identificador):
    for registro in ler_dados(nome_aba):
        if str(registro.get("id")) == str(identificador):
            return registro
    return None


# =========================================================
# INSERIR REGISTRO
# =========================================================

def inserir(nome_aba, dados):
    wb = abrir_planilha()

    try:
        if nome_aba not in wb.sheetnames:
            raise ValueError(f"Aba '{nome_aba}' não encontrada.")

        ws = wb[nome_aba]
        cabecalhos = cabecalhos_planilha(ws)

        if "id" not in cabecalhos:
            raise ValueError("A planilha precisa ter uma coluna ID.")

        coluna_id = cabecalhos.index("id") + 1

        ids = [
            ws.cell(row=linha, column=coluna_id).value
            for linha in range(2, ws.max_row + 1)
        ]

        ids_validos = [
            int(valor)
            for valor in ids
            if str(valor).isdigit()
        ]

        novo_id = max(ids_validos, default=0) + 1

        dados_normalizados = {
            normalizar_nome(chave): valor
            for chave, valor in dados.items()
        }
        dados_normalizados["id"] = novo_id

        nova_linha = [
            dados_normalizados.get(cabecalho)
            for cabecalho in cabecalhos
        ]

        ws.append(nova_linha)
        wb.save(ARQUIVO_EXCEL)

        return novo_id

    finally:
        wb.close()


# =========================================================
# ATUALIZAR REGISTRO
# =========================================================

def atualizar(nome_aba, identificador, dados):
    wb = abrir_planilha()

    try:
        if nome_aba not in wb.sheetnames:
            raise ValueError(f"Aba '{nome_aba}' não encontrada.")

        ws = wb[nome_aba]
        cabecalhos = cabecalhos_planilha(ws)

        if "id" not in cabecalhos:
            raise ValueError("A planilha precisa ter uma coluna ID.")

        coluna_id = cabecalhos.index("id") + 1

        dados_normalizados = {
            normalizar_nome(chave): valor
            for chave, valor in dados.items()
        }

        for linha in range(2, ws.max_row + 1):
            valor_id = ws.cell(row=linha, column=coluna_id).value

            if str(valor_id) == str(identificador):
                for coluna, cabecalho in enumerate(cabecalhos, start=1):
                    if cabecalho in dados_normalizados and cabecalho != "id":
                        ws.cell(
                            row=linha,
                            column=coluna,
                            value=dados_normalizados[cabecalho],
                        )

                wb.save(ARQUIVO_EXCEL)
                return True

        return False

    finally:
        wb.close()


# =========================================================
# EXCLUIR REGISTRO
# =========================================================

def excluir(nome_aba, identificador):
    wb = abrir_planilha()

    try:
        if nome_aba not in wb.sheetnames:
            raise ValueError(f"Aba '{nome_aba}' não encontrada.")

        ws = wb[nome_aba]
        cabecalhos = cabecalhos_planilha(ws)

        if "id" not in cabecalhos:
            raise ValueError("A planilha precisa ter uma coluna ID.")

        coluna_id = cabecalhos.index("id") + 1

        for linha in range(2, ws.max_row + 1):
            valor_id = ws.cell(row=linha, column=coluna_id).value

            if str(valor_id) == str(identificador):
                ws.delete_rows(linha, 1)
                wb.save(ARQUIVO_EXCEL)
                return True

        return False

    finally:
        wb.close()


# =========================================================
# BACKUP MANUAL
# =========================================================

def criar_backup():
    criar_estrutura()

    horario = datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = PASTA_BACKUP / f"backup_{horario}.xlsx"

    shutil.copy2(ARQUIVO_EXCEL, destino)
    return destino


# =========================================================
# EXECUÇÃO DIRETA
# =========================================================

if __name__ == "__main__":
    criar_estrutura()

    print("Sistema de armazenamento iniciado!")
    print(f"Planilha: {ARQUIVO_EXCEL}")
    print("Abas disponíveis:")

    for aba in ABAS:
        print(f"- {aba}")