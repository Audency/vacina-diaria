"use strict";
// Tudo que é seu (favoritos, "já li", anotações) fica só neste aparelho.
const EXEMPLO = new URLSearchParams(location.search).has("exemplo");
const CHAVE = EXEMPLO ? "vacina-diaria-exemplo" : "vacina-diaria", META = 150;
const tela = document.getElementById("tela");
let edicoes = [], erroDados = false, meus = lerMeus(), busca = "", filtro = "todos";

/* ---------- utilidades ---------- */
// Cria elementos sempre com texto puro: conteúdo externo nunca vira HTML.
function el(tag, props = {}, ...filhos) {
  const no = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) no.addEventListener(k.slice(2), v);
    else if (k === "href" && !/^(https:\/\/|#)/.test(v)) continue;
    else no.setAttribute(k, v === true ? "" : v);
  }
  no.append(...filhos.flat().filter(f => f != null && f !== false && f !== ""));
  return no;
}
const externo = (href, texto, classe) =>
  el("a", {href, target: "_blank", rel: "noopener noreferrer", class: classe}, texto);
const dataLocal = (d = new Date()) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const porExtenso = (iso, op = {weekday: "long", day: "numeric", month: "long"}) =>
  new Date(iso + "T12:00").toLocaleDateString("pt-BR", op);
const curta = iso => porExtenso(iso, {day: "2-digit", month: "2-digit", year: "numeric"});
const semAcento = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
let relogio;
function recado(texto) {
  const r = document.getElementById("recado");
  r.textContent = texto;
  clearTimeout(relogio);
  relogio = setTimeout(() => { r.textContent = ""; }, 3500);
}

/* ---------- seus dados ---------- */
function limpar(bruto) {
  const saida = {};
  if (!bruto || typeof bruto !== "object" || Array.isArray(bruto)) return saida;
  for (const [pmid, v] of Object.entries(bruto)) {
    if (!/^\d+$/.test(pmid) || !v || typeof v !== "object") continue;
    saida[pmid] = {
      fav: v.fav === true,
      lido: /^\d{4}-\d\d-\d\d$/.test(v.lido) ? v.lido : "",
      nota: typeof v.nota === "string" ? v.nota : "",
    };
  }
  return saida;
}
function lerMeus() {
  try { return limpar(JSON.parse(localStorage.getItem(CHAVE))); } catch { return {}; }
}
const meu = pmid => meus[pmid] || {fav: false, lido: "", nota: ""};
function salvar(pmid, mudanca) {
  meus = lerMeus(); // outra aba pode ter gravado
  meus[pmid] = {...meu(pmid), ...mudanca};
  return gravar();
}
function gravar() {
  try {
    localStorage.setItem(CHAVE, JSON.stringify(meus));
    navigator.storage?.persist?.();
    return true;
  } catch {
    recado("Não foi possível salvar neste aparelho.");
    return false;
  }
}

/* ---------- peças ---------- */
const artigos = () => {
  const vistos = new Set();
  return edicoes.filter(e => e.artigo && !vistos.has(e.artigo.pmid) && vistos.add(e.artigo.pmid))
    .map(e => ({...e.artigo, data: e.data}));
};
const fonte = a => `${a.autores.slice(0, 3).join(", ")}${a.autores.length > 3 || a.mais_autores ? " et al." : ""} · ${a.revista}, ${a.ano}`;
function selos(a) {
  const s = (texto, tipo = "") => el("span", {class: "selo " + tipo}, texto);
  return el("div", {class: "selos"},
    a.retratado && s("RETRATADO: não use este resultado", "grave"),
    a.preocupacao && s("Há expressão de preocupação", "grave"),
    a.preprint && s("Preprint: sem revisão por pares", "alerta"),
    a.classico && s("Clássico"), a.desenho && s(a.desenho));
}
function botao(a, campo, liga, desliga) {
  const b = el("button", {type: "button"});
  const pintar = () => {
    const ativo = !!meu(a.pmid)[campo];
    b.setAttribute("aria-pressed", ativo);
    b.textContent = ativo ? liga : desliga;
  };
  b.addEventListener("click", () => {
    const ativo = !!meu(a.pmid)[campo];
    salvar(a.pmid, {[campo]: campo === "lido" ? (ativo ? "" : dataLocal()) : !ativo});
    pintar();
  });
  pintar();
  return b;
}
const acoes = (a, ...mais) => el("div", {class: "acoes"},
  botao(a, "lido", "✓ Já li", "Marcar como lido"), botao(a, "fav", "★ Favorito", "☆ Favoritar"), ...mais);
const pergunta = (texto, resposta, n) => el("div", {}, el("p", {}, n ? `${n}. ${texto}` : texto),
  el("details", {}, el("summary", {}, "Ver resposta"), el("p", {}, resposta)));
const itemArtigo = a => {
  const m = meu(a.pmid);
  const marcas = [m.lido && "✓ lido", m.fav && "★ favorito", m.nota.trim() && "com anotação"].filter(Boolean);
  return el("li", {}, el("a", {class: "titulo", href: "#artigo/" + a.pmid}, a.titulo),
    el("p", {class: "suave"}, `${curta(a.data)} · ${a.revista}`),
    (a.retratado || a.preocupacao || a.preprint || a.desenho) && selos(a),
    marcas.length > 0 && el("p", {class: "suave"}, marcas.join(" · ")));
};

/* ---------- telas ---------- */
function vazio() {
  return erroDados
    ? [el("h1", {}, "Sem conexão"), el("p", {}, "Não consegui carregar as edições. Verifique a internet e tente de novo."),
       el("button", {type: "button", onclick: iniciar}, "Tentar de novo")]
    : [el("h1", {}, "Nenhuma edição ainda"), el("p", {}, "A primeira aparece aqui depois do primeiro e-mail enviado.")];
}
function telaHoje(data) {
  if (!edicoes.length) return vazio();
  const i = Math.max(0, edicoes.findIndex(e => e.data === data));
  const e = edicoes[i], partes = [];
  const titulo = porExtenso(e.data);
  partes.push(el("h1", {}, titulo[0].toUpperCase() + titulo.slice(1)));
  if (i === 0 && e.data !== dataLocal()) partes.push(el("p", {class: "suave"}, "Esta é a edição mais recente."));
  if (e.tipo === "semana") {
    const lista = artigos().filter(a => e.semana.includes(a.pmid));
    partes.push(el("h2", {}, "Revisão da semana"), ...e.perguntas.map((p, n) => pergunta(p.pergunta, p.resposta, n + 1)));
    if (lista.length) partes.push(el("h2", {}, "Artigos da semana"), el("ul", {class: "lista"}, lista.map(itemArtigo)));
  } else {
    const a = e.artigo;
    partes.push(a ? el("section", {class: "destaque"},
      el("a", {class: "titulo", href: "#artigo/" + a.pmid}, a.titulo), el("p", {class: "suave"}, fonte(a)), selos(a),
      a.resultado && el("blockquote", {lang: "en"}, a.resultado),
      acoes(a, el("a", {class: "botao", href: "#artigo/" + a.pmid}, "Abrir")))
      : el("p", {}, "Nenhum artigo passou nas checagens neste dia."));
    partes.push(el("h2", {}, "Notícias oficiais"), e.noticias.length
      ? el("ul", {class: "lista"}, e.noticias.map(n => el("li", {}, externo(n.link, n.titulo),
          el("p", {class: "suave"}, `${n.fonte} · ${curta(n.data)}`))))
      : el("p", {class: "suave"}, "Nenhuma notícia nova sobre os temas."));
    partes.push(el("h2", {}, e.conceito.titulo), el("p", {}, e.conceito.texto),
      el("h3", {}, "Pergunta de revisão"), pergunta(e.conceito.pergunta, e.conceito.resposta));
  }
  if (e.avisos.length) partes.push(el("details", {}, el("summary", {}, `Avisos das checagens (${e.avisos.length})`),
    e.avisos.map(v => el("p", {class: "suave"}, v))));
  const ir = (alvo, texto) => el("button", {type: "button", disabled: !alvo,
    onclick: () => { location.hash = "hoje/" + alvo.data; }}, texto);
  partes.push(el("div", {class: "acoes"}, ir(edicoes[i + 1], "← Anterior"), ir(edicoes[i - 1], "Seguinte →")));
  return partes;
}

function telaBiblioteca() {
  if (!edicoes.length) return vazio();
  const lista = el("ul", {class: "lista"}), total = el("p", {class: "suave", role: "status"});
  const filtros = {todos: "Todos", naolidos: "Não lidos", lidos: "Já li", favoritos: "Favoritos", notas: "Com anotação"};
  const passa = a => {
    const m = meu(a.pmid);
    return {todos: true, naolidos: !m.lido, lidos: !!m.lido, favoritos: m.fav, notas: !!m.nota.trim()}[filtro];
  };
  const pintar = () => {
    const palavras = semAcento(busca).split(/\s+/).filter(Boolean);
    const achados = artigos().filter(passa).filter(a => {
      const texto = semAcento([a.titulo, a.autores.join(" "), a.revista, a.ano, a.desenho, a.pmid, a.doi, meu(a.pmid).nota].join(" "));
      return palavras.every(p => texto.includes(p));
    });
    total.textContent = achados.length === 1 ? "1 artigo" : `${achados.length} artigos`;
    lista.replaceChildren(...achados.map(itemArtigo));
  };
  const botoes = Object.entries(filtros).map(([k, nome]) => el("button", {type: "button", "aria-pressed": String(k === filtro),
    onclick: ev => {
      filtro = k;
      botoes.forEach(b => b.setAttribute("aria-pressed", b === ev.currentTarget));
      pintar();
    }}, nome));
  const campo = el("input", {type: "search", placeholder: "Título, autor, desenho ou anotação", "aria-label": "Buscar na biblioteca",
    oninput: ev => { busca = ev.target.value; pintar(); }});
  campo.value = busca;
  pintar();
  return [el("h1", {}, "Biblioteca"), campo, el("div", {class: "filtros", role: "group", "aria-label": "Filtros"}, botoes), total, lista];
}

async function carregarResumo(pmid, destino) {
  destino.replaceChildren(el("p", {class: "suave"}, "Buscando no PubMed…"));
  try {
    const r = await fetch(`https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=${encodeURIComponent(pmid)}&retmode=xml&tool=vacina_diaria`);
    if (!r.ok) throw new Error(r.status);
    const xml = new DOMParser().parseFromString(await r.text(), "text/xml");
    const partes = [...xml.querySelectorAll("PubmedArticle > MedlineCitation > Article > Abstract > AbstractText")];
    if (!partes.length) {
      destino.replaceChildren(el("p", {}, "O PubMed não traz resumo deste artigo."));
      return;
    }
    const texto = partes.map(p => p.textContent).join("\n\n");
    destino.replaceChildren(
      el("div", {lang: "en"}, partes.map(p => el("p", {}, p.getAttribute("Label") && el("b", {}, p.getAttribute("Label") + ": "), p.textContent))),
      externo("https://translate.google.com/?sl=en&tl=pt&op=translate&text=" + encodeURIComponent(texto.slice(0, 4500)), "Traduzir no Google Tradutor"));
  } catch {
    destino.replaceChildren(el("p", {}, "Não consegui buscar o resumo agora."),
      el("button", {type: "button", onclick: () => carregarResumo(pmid, destino)}, "Tentar de novo"));
  }
}

function telaArtigo(pmid) {
  const a = artigos().find(x => x.pmid === pmid);
  if (!a) return [el("h1", {}, "Artigo não encontrado"), el("a", {class: "botao", href: "#biblioteca"}, "Ir para a Biblioteca")];
  const resumo = el("div"), estado = el("p", {class: "suave", role: "status"});
  const nota = el("textarea", {id: "nota", placeholder: "O que você levaria para a sua equipe?", oninput: () => {
    estado.textContent = salvar(pmid, {nota: nota.value}) ? "Salvo neste aparelho." : "Não salvo.";
  }});
  nota.value = meu(pmid).nota;
  carregarResumo(pmid, resumo);
  return [
    el("h1", {}, a.titulo), el("p", {class: "suave"}, fonte(a)), selos(a), acoes(a),
    a.resultado && el("h2", {}, "Resultado com IC 95%"), a.resultado && el("blockquote", {lang: "en"}, a.resultado),
    a.vies && el("h2", {}, "Viés para procurar"),
    a.vies && el("p", {}, `Típico deste desenho, não é avaliação deste estudo: ${a.vies}`),
    el("h2", {}, "Resumo no PubMed"), resumo,
    el("label", {for: "nota"}, "Suas anotações"), nota, estado,
    el("p", {class: "suave"}, "Não anote dados internos nem de pacientes."),
    el("h2", {}, "Ler o original"),
    el("div", {class: "acoes"}, a.pmcid && externo(`https://pmc.ncbi.nlm.nih.gov/articles/${a.pmcid}/`, "Texto completo grátis", "botao forte"),
      externo("https://doi.org/" + a.doi, "Revista (DOI)", "botao"), externo(`https://pubmed.ncbi.nlm.nih.gov/${pmid}/`, "PubMed", "botao")),
    el("p", {class: "suave"}, `DOI ${a.doi} · PMID ${pmid}`),
  ];
}

function telaProgresso() {
  const lidos = Object.entries(meus).filter(([, m]) => m.lido);
  const limite = new Date(); limite.setDate(limite.getDate() - 364);
  const ano = lidos.filter(([, m]) => m.lido >= dataLocal(limite)).length;
  const semana = new Date(); semana.setDate(semana.getDate() - 6);
  const numero = (n, nome) => el("div", {}, el("b", {}, String(n)), el("span", {class: "suave"}, nome));
  const desenhos = {}, mapa = new Map(artigos().map(a => [a.pmid, a]));
  lidos.forEach(([p]) => { const d = mapa.get(p)?.desenho || "Outro ou não identificado"; desenhos[d] = (desenhos[d] || 0) + 1; });
  const arquivo = el("input", {type: "file", accept: "application/json,.json", hidden: true, onchange: importar});
  return [
    el("h1", {}, "Progresso"),
    el("p", {}, `${ano} de ${META} artigos lidos nos últimos 12 meses`),
    el("progress", {max: META, value: Math.min(ano, META), "aria-label": "Meta anual de leitura"}),
    el("div", {class: "numeros"}, numero(lidos.filter(([, m]) => m.lido >= dataLocal(semana)).length, "em 7 dias"),
      numero(Object.values(meus).filter(m => m.fav).length, "favoritos"), numero(Object.values(meus).filter(m => m.nota.trim()).length, "anotações")),
    el("h2", {}, "Desenhos que você já leu"),
    lidos.length ? Object.entries(desenhos).sort((a, b) => b[1] - a[1]).map(([d, n]) => el("div", {class: "dupla"}, el("span", {}, d), el("b", {}, String(n))))
      : el("p", {class: "suave"}, "Marque um artigo como lido para começar."),
    el("h2", {}, "Cópia de segurança"),
    el("p", {}, "Seus dados ficam só neste aparelho. Se você limpar o navegador ou trocar de celular, eles somem. Salve uma cópia de vez em quando."),
    el("div", {class: "acoes"}, el("button", {type: "button", onclick: exportar}, "Salvar cópia"),
      el("button", {type: "button", onclick: () => arquivo.click()}, "Restaurar cópia"), arquivo),
  ];
}
function exportar() {
  const url = URL.createObjectURL(new Blob([JSON.stringify(meus, null, 1)], {type: "application/json"}));
  const a = document.createElement("a");
  a.href = url;
  a.download = `vacina-diaria-${dataLocal()}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
async function importar(ev) {
  try {
    const novos = limpar(JSON.parse(await ev.target.files[0].text()));
    const n = Object.keys(novos).length;
    if (!n) throw new Error("vazio");
    meus = lerMeus();
    // Junta em vez de substituir: nada do que já está aqui é apagado.
    for (const [p, v] of Object.entries(novos)) {
      const m = meu(p), a = m.nota.trim(), b = v.nota.trim();
      meus[p] = {fav: m.fav || v.fav, lido: m.lido || v.lido, nota: !a || b.includes(a) ? v.nota : !b || a.includes(b) ? m.nota : `${m.nota}\n\n${v.nota}`};
    }
    if (gravar()) { mostrar(); recado(n === 1 ? "1 artigo restaurado." : `${n} artigos restaurados.`); }
  } catch { recado("Este arquivo não é uma cópia válida."); }
}

/* ---------- navegação ---------- */
function mostrar() {
  const [aba, valor] = location.hash.slice(1).split("/");
  const telas = {biblioteca: telaBiblioteca, progresso: telaProgresso, artigo: () => telaArtigo(valor)};
  tela.replaceChildren(...(telas[aba] || (() => telaHoje(valor)))().flat().filter(Boolean));
  const atual = aba === "artigo" ? "biblioteca" : telas[aba] ? aba : "hoje";
  document.querySelectorAll("nav a").forEach(a => {
    if (a.hash === "#" + atual) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
}
async function carregar() {
  const r = await fetch(EXEMPLO ? "dados/exemplo.json" : "dados/edicoes.json", {cache: "no-cache"});
  if (!r.ok) throw new Error(r.status);
  return r.json();
}
async function iniciar() {
  try { edicoes = await carregar(); erroDados = false; } catch { erroDados = true; }
  mostrar();
}
window.addEventListener("hashchange", () => { mostrar(); scrollTo(0, 0); tela.focus({preventScroll: true}); });
// App reaberto no dia seguinte: busca a edição nova, sem interromper quem está escrevendo.
document.addEventListener("visibilitychange", async () => {
  if (document.hidden || !edicoes.length) return;
  try {
    const novas = await carregar();
    if (JSON.stringify(novas) === JSON.stringify(edicoes)) return;
    edicoes = novas;
    if (!location.hash.startsWith("#artigo/")) mostrar();
  } catch { /* sem internet: continua com o que já tem */ }
});
document.getElementById("exemplo").hidden = !EXEMPLO;
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
iniciar();
