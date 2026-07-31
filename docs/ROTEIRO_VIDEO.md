# Roteiro do vídeo — DocIntel (LinkedIn + portfólio)

**Duração alvo:** 60–90s (LinkedIn corta atenção em ~30s; os primeiros 5s decidem tudo)
**Formato:** screen recording 1920×1080, sem narração ao vivo — legendas na edição
**Trilha:** algo sóbrio; o produto é fintech, não startup de growth

---

## Antes de gravar (checklist)

- [ ] `ollama serve` rodando + `qwen2.5vl:3b` puxado → o chip do topo precisa dizer **`qwen2.5vl:3b · local`**, não `stub`
- [ ] Banco limpo: `rm backend/vantis.db` (fila de revisão zerada)
- [ ] Navegador em tela cheia, 1500px+ de largura, **zoom 100%**
- [ ] Nenhuma aba/extensão/notificação visível — gravar em janela limpa ou perfil novo
- [ ] Ter `invoice_001.png` e `paystub_001.png` já no desktop para arrastar
- [ ] Rodar `python -m app.evals --save` ANTES, para o painel de Evaluation ter baseline e mostrar o diff

---

## Cena a cena

### 0:00–0:06 — o gancho (não comece pelo login)
Tela já aberta no dashboard vazio. **Arraste o invoice** para o painel direito.
> Legenda: `Document intelligence running on a laptop GPU — nothing leaves the machine.`

### 0:06–0:20 — a extração acontecendo
Os campos caem em cascata (o stagger de 40ms faz isso sozinho). Deixe rodar sem mexer.
> Legenda: `Local Qwen2.5-VL reads the page. Every field comes back with a value, a confidence and a box.`

### 0:20–0:32 — **a cena que vende** 🎯
Passe o mouse devagar por 3–4 campos, um de cada vez. O box acende no documento com o rótulo.
Termine num campo **âmbar** (baixa confiança) — o traço tracejado aparece.
> Legenda: `Hover any field and it shows you where it read it. Not "trust me" — evidence.`

### 0:32–0:44 — o gate
Clique na aba **Review** (o badge já mostra o número).
Corrija um campo e clique em **Confirm** — ele some da fila.
> Legenda: `Below the confidence gate, a person decides. Each correction becomes a new eval case.`

### 0:44–1:00 — o diferencial de engenharia
Aba **Evaluation**. Deixe o número de **escaped errors** visível por 2s inteiros.
Depois role até a tabela de calibração.
> Legenda: `Accuracy is vanity. What ships a model is escaped errors — wrong AND auto-approved.`
> Legenda 2: `And whether its confidence means anything at all.`

### 1:00–1:12 — o argumento de negócio
Aba **Ops**. Foque no `$0.00` por documento vs. o equivalente hospedado e o custo mensal evitado.
> Legenda: `Local inference: no per-document bill, no data-processing agreement.`

### 1:12–1:20 — fecho
Volte para o documento com um box aceso. Congele.
> Legenda final: `Built in a weekend. Code + evals on GitHub.`

---

## Texto do post no LinkedIn

```
Most document-AI demos stop at "look, the model read it".

The interesting part is what happens when it reads it wrong.

I spent a weekend building DocIntel: invoices and payslips read by a
vision-language model running locally (Qwen2.5-VL, no cloud, no API bill),
where every extracted value comes back with three things — the value, a
bounding box showing where it was read, and a confidence score.

Above the confidence gate: auto-approved.
Below it: goes to a human, with the box already highlighted.

And because extraction is non-deterministic, it ships with an eval harness
that runs a golden set and reports the number that actually decides a
release — escaped errors: fields that were wrong AND auto-approved,
meaning nobody looked.

A model that loses a point of accuracy but flags its own mistakes is safer
to deploy than one that's confidently wrong. That trade-off is invisible
until you measure it.

Stack: Qwen2.5-VL via Ollama · FastAPI · Pydantic (schema-driven prompts) ·
React + TypeScript · SQLite

Adding a new document type = one Pydantic model. Not a new pipeline.

Code and evals: github.com/Rasantis/docintel

#ComputerVision #LLM #DocumentAI #MachineLearning #Fintech
```

**Nos comentários** (o LinkedIn premia quem responde no próprio post):
> The confidence gate threshold (0.85) isn't from a paper — it's from the calibration
> table. In the 0.85–0.95 band the model was right ~X% of the time, so anything below
> that is where errors escape. Moving the threshold is a business decision: fewer escaped
> errors means more human review. That's the dial, and it's the whole job.

---

## Onde publicar

| Onde | O quê |
|---|---|
| **LinkedIn** | vídeo + texto acima (formato que já te deu 42k impressões: projeto técnico + vídeo + detalhe técnico nos comentários) |
| **Portfólio** | novo case em `rasantis.github.io` — mesma estrutura dos outros (vídeo + descrição + arquitetura) |
| **GitHub** | repo público, pinned. Topics: `document-ai`, `vlm`, `ollama`, `rag`, `llm-evaluation`, `fastapi`, `react` |
| **Boost Mortgage** | manda o link direto pro recrutador: eles pediram "document processing/OCR" e "LLM systems beyond simple API integrations" — está tudo aqui |

---

## Se perguntarem em entrevista

**"Por que local em vez de API?"**
Custo por documento zero em volume alto, e principalmente compliance: holerite tem
salário, fatura tem CNPJ e dados bancários. Mandar para terceiro vira DPA, revisão de
fornecedor e política de retenção. O modelo de 3B roda na máquina que já tem os arquivos.

**"Como você sabe que funciona?"**
Golden set + eval harness. Mede acurácia por campo, calibração da confiança e diff contra
o baseline. A métrica que uso para decidir release não é acurácia — é escaped error.

**"E se o modelo errar?"**
Ele erra. Por isso o gate: abaixo do limiar vai para humano com o box destacado. O
objetivo não é acurácia perfeita, é **nenhum erro passar sem alguém ver**.

**"Como adiciona um tipo de documento novo?"**
Um modelo Pydantic novo em `schemas.py`. O prompt é gerado do schema, a validação lê o
schema, o eval lê o schema. Sem tocar no pipeline.
