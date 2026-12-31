# Apresentação: GADAP Studio

Versão 2, 30/12/2026. Do GADAP Studio para o GADAP Hub (ERP), o GADAP CRM, o GADAP POOLS e o GADAP Mail.
O original fica no projeto do Studio (`C:\GADAP Insta`), em `docs/`. Os outros projetos guardam uma cópia.

## Quem somos

O GADAP Studio organiza a produção de conteúdo para redes sociais de várias marcas: criação da peça, revisão editorial, aprovação visual, agendamento e fechamento mensal.

- **Tecnologia:** Next.js, FastAPI, Supabase (projeto próprio) e Cloudflare R2.
- **Acesso:** somente por link de convite, com verificação em duas etapas para funções sensíveis.
- **Isolamento:** por marca. Uma empresa (CNPJ) pode ter várias marcas.

## Situação de hoje

| Parte | Situação |
|---|---|
| Acessos, empresas, marcas, Estúdio e Séries | Funcionando em ambiente local |
| Geração de vídeo, Calendário, Faturamento, Portal e publicação no Instagram | Etapa futura |
| Publicação do sistema na internet | Ainda não feita |
| Integração com os outros sistemas | Não existe. Nada foi ligado |

## O que propomos (nada disso está combinado ou construído)

- Seguir o contrato que já existe: empresa reconhecida pelo CNPJ, um segredo por par de sistemas, pedidos assinados e entrada única de 60 segundos.
- **CRM:** contrato de conteúdo ganho no CRM viraria empresa e marca no Studio.
- **Hub:** fechamento consolidado no Studio viraria cobrança no Hub.
- **Hub e POOLS:** fotos de obra ou piscina entregue virariam sugestão de peça, só com autorização de uso de imagem registrada.

## Atenção: domínio gadap.com.br

O GADAP Mail e o Studio têm código que cria regras de encaminhamento na mesma zona da Cloudflare (`scripts/setup_cloudflare_email_routing.py`, no Studio).
**Decidido por Daniel em 30/12/2026:** o GADAP Mail é o único responsável pelos endereços `@gadap.com.br`. O Studio faz só a ativação inicial, quando o DNS trocar. Depois disso, os outros projetos pedem endereços ao GADAP Mail.

## Identidade dos manuais

A estrutura é a mesma em todos: prefácio, ordem dos capítulos e tom, conforme `docs/marca/DIRETRIZES_EDITORIAIS.md`. O tema da capa muda.

| Sistema | Tema da capa | Situação |
|---|---|---|
| GADAP Hub (ERP) | Parede de tijolos | Em uso |
| GADAP POOLS | Água | Definido por Daniel |
| GADAP Studio | Rolos de filme, com os formatos Reel, Carrossel, Imagem e Story | Definido por Daniel, em uso |
| GADAP CRM | Balões de conversa ligados por uma linha, do primeiro contato ao aceite | Definido por Daniel, falta aplicar nos manuais |

**Composição comum da capa:** fundo azul-noite, marca em quadro branco no alto, título ao centro e tema na base. O gerador do Studio é `scripts/build_manuals.py`.
