/* Painel de quem cuida do site: cria, muda e publica as vaquinhas sem precisar de programador.

   Não existe servidor nem cadastro. Cada mudança vira uma gravação no repositório do site no GitHub, feita com
   uma chave que só mexe nele. A chave fica neste aparelho, embaralhada com a senha do painel, e só é aberta na
   memória, enquanto o painel está destrancado. Quem confere e publica é o GitHub (ferramentas/no_github.py): o
   que pode desviar dinheiro (chave PIX, conta do PIX automático, foto, contato) só vai ao ar depois de confirmado na
   conta do GitHub, e essa confirmação a chave guardada aqui não consegue dar.

   Vale a mesma regra do site.js: nada de innerHTML. Todo elemento nasce em h(), e texto é sempre só texto. */
(function () {
  'use strict';

  const V = window.Vaquinha;
  const SVG = 'http://www.w3.org/2000/svg';
  const tela = document.getElementById('conteudo');
  const topo = document.getElementById('pn-acoes');
  const { nome: NOME, repositorio: REPO, oficial: OFICIAL, perfilExemplo: PERFIL_DE_EXEMPLO } = tela.dataset;
  const [CONTA, NOME_DO_REPO = ''] = REPO.split('/');
  // A demonstração neste computador (ferramentas/painel_local.py) troca estes três endereços.
  const API = tela.dataset.api || 'https://api.github.com';
  const GITHUB = tela.dataset.github || 'https://github.com';
  const PAGAMENTOS = tela.dataset.pagamentos || '';      // vazio: o servidor que está nos dados do site
  const SERVIDOR_MONTADO = 'https://pagamentos.redeajuda.workers.dev';      // já criado na Cloudflare de quem recebe: vem preenchido
  const VERSAO_DA_API = '2026-03-10';
  const RAMO = 'main';
  const DADOS = 'dados/campanhas.json';
  const FLUXO = '.github/workflows/publicar.yml';
  const AMBIENTE = 'aprovacao';
  // Fotos das vaquinhas. O resto de img/ faz parte do programa: mexer nele trava a publicação.
  // A mesma regra está em ferramentas/no_github.py e no publicar.yml.
  const FOTO_DE_VAQUINHA = /^img\/[A-Za-z0-9._-]+\/[A-Za-z0-9._/-]+\.([Jj][Pp][Ee]?[Gg]|[Pp][Nn][Gg]|[Ww][Ee][Bb][Pp])$/;
  const DIAS_DA_CHAVE = 366;
  const MINUTOS_ABERTO = 15;
  const CATEGORIAS = ['Saúde', 'Moradia', 'Alimentação', 'Educação', 'Animais', 'Emergência', 'Família'];
  const NOVA = '(nova)';

  const estado = { chave: '', login: '', autor: null, criada: '', base: null, anterior: '', enviadoEm: 0, ultima: null, toque: 0,
    totais: {}, totaisEm: 0 };       // o que o PIX automático somou em cada vaquinha, e quando o servidor respondeu
  const fotosDaqui = new Map();      // caminho -> endereço de uma foto mandada agora, que o site ainda não tem
  let paraLigar = [], limpezas = []; // o que começa quando a tela aparece e o que para quando ela sai
  let vezDaTela = 0;


  // ================================================================ ajudantes

  function h(nome, props, ...filhos) {
    const [tag, ...classes] = nome.split('.');
    const el = document.createElement(tag);
    if (classes.length) el.className = classes.join(' ');
    for (const [p, v] of Object.entries(props || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (p.startsWith('on')) el.addEventListener(p.slice(2), v);
      else if (p === 'value' || p === 'checked' || p === 'disabled') el[p] = v;
      else if (p === 'class') el.className += ' ' + v;
      else el.setAttribute(p, v === true ? '' : String(v));
    }
    return por(el, filhos);
  }

  function por(el, filhos) {
    for (const f of [filhos].flat(Infinity)) if (f || f === 0) el.append(f);
    return el;
  }

  function trocar(el, ...filhos) { el.replaceChildren(); return por(el, filhos); }

  function icone(nome, classe) {
    const svg = document.createElementNS(SVG, 'svg');
    const props = { class: 'icone' + (classe ? ' ' + classe : ''), viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor',
      'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true', focusable: 'false' };
    for (const p in props) svg.setAttribute(p, props[p]);
    const uso = document.createElementNS(SVG, 'use');
    uso.setAttribute('href', '#i-' + nome);
    svg.append(uso);
    return svg;
  }

  // Textos do próprio painel: o que está entre ** vira negrito. Nunca usar com texto digitado.
  const frase = (texto) => texto.split('**').map((parte, i) => (i % 2 ? h('strong', null, parte) : parte));

  const dormir = (ms) => new Promise((ok) => setTimeout(ok, ms));
  const reais = V.reais;
  const numero = (v, casas = 2) => v.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas });
  const centavos = (v) => Math.round(v * 100) / 100;
  const plural = (n, um, muitos) => `${n.toLocaleString('pt-BR')} ${n === 1 ? um : muitos}`;
  const dois = (n) => String(n).padStart(2, '0');
  const diaIso = (d) => `${d.getFullYear()}-${dois(d.getMonth() + 1)}-${dois(d.getDate())}`;
  const dataBr = (iso) => (/^\d{4}-\d\d-\d\d$/.test(iso || '') ? iso.split('-').reverse().join('/') : iso || '');
  const semAcento = (t) => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const limpo = (t) => String(t || '').replace(/\s+/g, ' ').trim();
  const pausado = (ms, fazer) => { let r; return (...a) => { clearTimeout(r); r = setTimeout(() => fazer(...a), ms); }; };

  function dataHora(momento) {
    const d = new Date(momento);
    return `${dataBr(diaIso(d))} às ${dois(d.getHours())}:${dois(d.getMinutes())}`;
  }
  function quandoFoi(momento) {
    const dias = Math.round((new Date(diaIso(new Date())) - new Date(diaIso(new Date(momento)))) / 864e5);
    return dias === 0 || dias === 1 ? dataHora(momento).replace(/^\S+/, dias ? 'ontem' : 'hoje') : dataHora(momento);
  }

  const emBytes = (texto) => new TextEncoder().encode(texto);
  function paraB64(bytes) {
    let s = '';
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    return btoa(s);
  }
  function deB64(b64) { return Uint8Array.from(atob(b64.replace(/\s/g, '')), (c) => c.charCodeAt(0)); }

  function guardado(chave) {
    try { return JSON.parse(localStorage.getItem(chave)); } catch { return null; }
  }
  function guardar(chave, valor) {
    try {
      if (valor === null) localStorage.removeItem(chave); else localStorage.setItem(chave, JSON.stringify(valor));
      return true;
    } catch { return false; }
  }


  // ================================================================ regras (as mesmas do gerador)

  const EMAIL_PIX = /^[a-z0-9.!#$&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/;

  function cpfValido(cpf) {
    if (!/^\d{11}$/.test(cpf) || cpf === cpf[0].repeat(11)) return false;
    return [9, 10].every((n) => {
      let soma = 0;
      for (let i = 0; i < n; i++) soma += Number(cpf[i]) * (n + 1 - i);
      return ((soma * 10) % 11) % 10 === Number(cpf[n]);
    });
  }

  // Só de números ou com letras (a partir de julho de 2026): cada caractere vale o código dele menos 48.
  function cnpjValido(cnpj) {
    if (!/^[0-9A-Z]{12}\d{2}$/.test(cnpj) || cnpj === cnpj[0].repeat(14)) return false;
    return [12, 13].every((n) => {
      let soma = 0;
      for (let i = 0; i < n; i++) soma += (cnpj.charCodeAt(i) - 48) * (((n - 1 - i) % 8) + 2);
      const resto = soma % 11;
      return (resto < 2 ? 0 : 11 - resto) === Number(cnpj[n]);
    });
  }

  function telefoneDoBrasil(digitos) {
    const m = /^55([1-9][1-9])(\d+)$/.exec(digitos);
    if (!m) return '';
    return /^9\d{8}$/.test(m[2]) || /^[2-5]\d{7}$/.test(m[2]) ? '+' + digitos : '';
  }

  // Igual a ferramentas/chaves_pix.py. Devolve { tipo, chave, avisos } ou { erro }.
  function conferirChave(bruta) {
    const chave = String(bruta || '').trim();
    const avisos = [];
    if (!chave) return { erro: 'Digite a chave PIX.' };
    if (chave.includes('@')) {
      if (/\s/.test(chave)) return { erro: 'A chave de e-mail tem espaço no meio.' };
      const email = chave.toLowerCase();
      if (email.length > 77) return { erro: 'Chave de e-mail com mais de 77 letras não existe no PIX.' };
      if (!EMAIL_PIX.test(email)) return { erro: 'Isto não parece um e-mail válido.' };
      return { tipo: 'e-mail', chave: email, avisos };
    }
    if (/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(chave)) return { tipo: 'chave aleatória', chave: chave.toLowerCase(), avisos };
    if (chave.startsWith('+')) {
      const digitos = chave.slice(1).replace(/[\s().-]/g, '');
      const tel = telefoneDoBrasil(digitos);
      if (!tel) return { erro: 'Este telefone não é válido. Use +55, o DDD e o número (ex.: +5511912345678).' };
      avisos.push('É um telefone, e ele vai aparecer para todo mundo no site. Para mais privacidade, prefira uma chave aleatória.');
      return { tipo: 'telefone', chave: tel, avisos };
    }
    const semPontos = chave.replace(/[\s./()-]/g, '').toUpperCase();
    const pareceCelular = /^[1-9][1-9]9\d{8}$/.test(semPontos);
    if (/^\d{11}$/.test(semPontos)) {
      if (cpfValido(semPontos)) {
        if (pareceCelular) avisos.push(`Foi lida como CPF, mas também parece um celular. Se for celular, escreva +55${semPontos}.`);
        avisos.push('É um CPF, e ele vai aparecer para todo mundo no site. Para mais privacidade, prefira uma chave aleatória ou de e-mail.');
        return { tipo: 'CPF', chave: semPontos, avisos };
      }
      if (pareceCelular) return { erro: `Isto parece um celular. Chave de telefone começa com +55: escreva +55${semPontos}.` };
      return { erro: 'Este CPF não existe: algum número foi digitado errado.' };
    }
    if (/^[0-9A-Z]{12}\d{2}$/.test(semPontos)) {
      if (cnpjValido(semPontos)) return { tipo: 'CNPJ', chave: semPontos, avisos };
      return { erro: 'Este CNPJ não existe: algum número foi digitado errado.' };
    }
    const digitos = chave.replace(/\D/g, '');
    if (digitos === semPontos && (digitos.length === 12 || digitos.length === 13) && telefoneDoBrasil(digitos)) {
      return { erro: `Isto parece um telefone. Escreva com o + na frente: ${telefoneDoBrasil(digitos)}.` };
    }
    if (digitos === semPontos && digitos.length === 10) return { erro: 'Isto parece um telefone. Chave de telefone começa com +55 e o DDD.' };
    return { erro: 'Isto não é CPF, CNPJ, telefone (+55…), e-mail nem chave aleatória.' };
  }

  // O endereço que a Cloudflare dá ao servidor de pagamentos (a mesma regra está no gerar.py), ou '' se não for um.
  function lerServidor(texto) {
    const achado = /^(?:https?:\/\/)?([a-z0-9-]{1,63}\.[a-z0-9-]{1,63}\.workers\.dev)(?:[/?#]|$)/i.exec(limpo(texto));
    return achado ? 'https://' + achado[1].toLowerCase() : '';
  }

  function idDoTitulo(titulo, usados) {
    let base = semAcento(titulo).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
    if (base.length > 48) base = base.slice(0, 48).replace(/-[^-]*$/, '');
    // O Windows não deixa criar pastas com estes nomes, e o gerador também roda nele.
    if (!base || /^(con|prn|aux|nul|com\d|lpt\d)$/.test(base)) base = base ? `vaquinha-${base}` : 'vaquinha';
    let id = base;
    for (let n = 2; usados.has(id); n++) id = `${base}-${n}`;
    return id;
  }

  // Aceita "@perfil", "perfil" ou o link do perfil. Devolve null se não der para entender.
  function lerInstagram(texto) {
    const t = limpo(texto).replace(/^(https?:\/\/)?(www\.)?instagram\.com\//i, '').replace(/^@/, '').replace(/[/?].*$/, '');
    return !t || /^[A-Za-z0-9._]{1,30}$/.test(t) ? t : null;
  }
  function lerWhatsapp(texto) {
    const n = String(texto || '').replace(/\D/g, '').replace(/^0+/, '');
    if (!n) return '';
    const com55 = n.length === 10 || n.length === 11 ? '55' + n : n;
    return telefoneDoBrasil(com55) ? com55 : null;
  }
  function lerFacebook(texto) {
    const t = limpo(texto);
    if (!t) return '';
    try {
      const u = new URL(/^https?:\/\//i.test(t) ? t.replace(/^http:/i, 'https:') : 'https://' + t);
      const serve = /^((www|m|web)\.)?facebook\.com$|^(www\.)?fb\.com$|^fb\.me$/.test(u.hostname);
      return serve && u.pathname.length > 1 ? u.href : null;
    } catch { return null; }
  }
  function lerEmail(texto) {
    const t = limpo(texto);
    return !t || /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(t) ? t : null;
  }

  const ehExemplo = (c) => c.exemplo === true;
  const aberta = (c) => (c.status || 'aberta') === 'aberta';
  const semBarra = (caminho) => String(caminho || '').replace(/^\/+/, '');
  const automatica = (c) => !!c.mercadopago && c.mercadopago.ligado === true;
  // O servidor do PIX automático, a conta em que ele recebe e o nome que o banco mostra. null se ainda não foi ligado.
  const ligacao = (site) => (site.pagamentos && lerServidor(site.pagamentos.servidor) ? site.pagamentos : null);
  // Os selos das chaves PIX que podem receber, gravados no teste de R$ 1,00. O site recusa PIX para qualquer outra (confere,
  // no site.js). Para gente, basta o começo do selo: é o que aparece também na confirmação do GitHub.
  const travados = (p) => (Array.isArray(p.selos_pix) ? p.selos_pix : []);
  const seloCurto = (selo) => String(selo).slice(0, 8);
  // Para onde vai o dinheiro de uma vaquinha: [conta, de quem é]. Só o que está preenchido certo. Quando há dois, o segundo
  // é a reserva.
  const destinos = (c, site) => [
    automatica(c) && ligacao(site) && [`Mercado Pago, conta nº ${site.pagamentos.conta}`, site.pagamentos.titular],
    c.pix && !conferirChave(c.pix.chave).erro && [c.pix.chave, c.pix.titular],
  ].filter(Boolean);
  // Liga, desliga ou muda a frase do PIX automático sem perder o que ele já somou.
  function mudarAutomatico(c, novo) {
    const { valor, doacoes, em } = c.mercadopago || {};
    c.mercadopago = { ligado: false, ...novo, ...(valor > 0 && { valor, doacoes, em }) };
  }
  function fotosUsadas(dados) {
    const usadas = [dados.site.imagem_compartilhar];
    for (const c of dados.campanhas) usadas.push(c.capa, c.anuncio && c.anuncio.foto);
    return new Set(usadas.filter(Boolean).map(semBarra));
  }

  // Daqui até vaiPedirConfirmacao, a mesma conta de ferramentas/no_github.py. É só para avisar antes: quem decide o que
  // precisa de confirmação é o GitHub.
  const SENSIVEL = new RegExp('(?![a-z0-9])[\\p{L}\\p{N}]|https?:|www\\.|@|\\barroba\\b|\\bponto com\\b|[a-z0-9]_[a-z0-9]'
    + '|[a-z0-9-]+\\.(com|net|org|br|me|ly|la|li|link|site|online|app|shop|store|xyz|info|top|io|co|bio|page|dev)\\b'
    + '|\\d(?:[^a-z0-9]{0,3}\\d){8}|(?:\\b(?:zero|uma?|dois|duas|tres|quatro|cinco|seis|meia|sete|oito|nove)\\b\\W{0,3}){5}'
    + '|\\bconta\\b\\D{0,15}\\d{3}|[0-9a-f]{8}-[0-9a-f]{4}-'
    + '|\\$[a-z]|\\b(infinite\\W{0,3}(?:pay|tag)|mercado\\W{0,3}pago|pag\\W{0,3}(?:seguro|bank)|pic\\W{0,3}pay|mpago)\\b'
    + '|\\b(pix|chave|whats\\w*|wpp|zap\\w*|telegram|insta|instagram|facebook|direct|agencia)\\b', 'u');
  const semDisfarce = (t) => t.normalize('NFKD').replace(/[\p{Mn}\p{Cf}]/gu, '').toLowerCase();

  // As frases da vaquinha que falam de contato, link ou pagamento.
  function trechosSensiveis(c) {
    const textos = [c.titulo, c.resumo, c.beneficiario, c.categoria, c.capa_descricao, ...(c.historia || []), ...(c.uso_do_dinheiro || []).map((i) => i.item),
      c.pix && c.pix.relacao, c.mercadopago && c.mercadopago.relacao, c.anuncio && c.anuncio.frase];
    const juntos = textos.filter(Boolean).join('\n').replace(/\n+(?=[^\p{L}\n]{0,3}\d)/gu, ' ');
    return juntos.replace(/([.!?…;])\s+(?!\d)/g, '$1\n').split('\n').map(limpo).filter((f) => SENSIVEL.test(semDisfarce(f)));
  }

  function vaiPedirConfirmacao(antes, depois) {
    const motivos = new Set();
    const velhas = new Map(antes.campanhas.map((c) => [c.id, c]));
    const pix = (c) => JSON.stringify(['chave', 'titular', 'cidade'].map((k) => limpo(c.pix && c.pix[k])));
    const conta = (site) => JSON.stringify(['servidor', 'conta', 'titular'].map((k) => limpo(site.pagamentos && site.pagamentos[k])));
    const trava = (site) => JSON.stringify(site.pagamentos ? travados(site.pagamentos) : []);
    for (const c of depois.campanhas) {
      const velha = velhas.get(c.id);
      if (!velha || ehExemplo(velha) !== ehExemplo(c)) { motivos.add('é uma vaquinha nova'); continue; }
      if (pix(velha) !== pix(c)) motivos.add('muda a chave PIX');
      if (automatica(velha) !== automatica(c)) motivos.add(automatica(c) ? 'liga o PIX automático' : 'desliga o PIX automático');
      if (semBarra(velha.capa) !== semBarra(c.capa)) motivos.add('muda a foto');
      const conhecidos = new Set(trechosSensiveis(velha).map((f) => f.toLowerCase()));
      if (trechosSensiveis(c).some((f) => !conhecidos.has(f.toLowerCase()))) motivos.add('tem contato ou pagamento no texto');
    }
    if (conta(antes.site) !== conta(depois.site)) motivos.add('muda a conta do PIX automático');
    if (trava(antes.site) !== trava(depois.site)) motivos.add('muda a trava do PIX automático');
    const campos = Object.keys({ ...antes.site, ...depois.site }).filter((k) => k !== 'pagamentos');
    if (campos.some((k) => JSON.stringify(antes.site[k] || '') !== JSON.stringify(depois.site[k] || ''))) motivos.add('muda os dados do site');
    return [...motivos];
  }


  // ================================================================ cofre: a chave guardada neste aparelho

  const COFRE = 'painel-cofre';
  const ERROS_DE_SENHA = 'painel-erros';
  const RASCUNHOS = 'painel-rascunhos';
  const VOLTAS = 600000;
  const SENHAS_COMUNS = new RegExp('^((minha|nova|a|o)?(senha|chave|mudar|trocar|teste|admin|administrador|painel|site|github|vaquinhas?|doacao|doacoes|doar|ajuda|pix|mercadopago'
    + '|brasil|deus|jesus|jesuscristo|deusefiel|deusnocomando|amor|(eu)?teamo|familia|felicidade|saudade|princesa|princesinha|bomdia|futebol'
    + '|flamengo|corinthians|palmeiras|saopaulo|santos|vasco|gremio|internacional|cruzeiro|atletico|botafogo|fluminense|bahia'
    + '|maria|jose|joao|ana|pedro|paulo|lucas|gabriel|miguel|arthur|davi|rafael|mateus|carlos|marcos|antonio|francisco|juliana|fernanda|patricia|leticia|amanda|bruna|julia))?$');

  async function chaveDaSenha(senha, sal, voltas) {
    const bruta = await crypto.subtle.importKey('raw', emBytes(senha.normalize('NFC')), 'PBKDF2', false, ['deriveKey']);
    return crypto.subtle.deriveKey({ name: 'PBKDF2', hash: 'SHA-256', salt: sal, iterations: voltas }, bruta,
      { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
  }

  async function fecharCofre(senha, segredo) {
    const sal = crypto.getRandomValues(new Uint8Array(16));
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const chave = await chaveDaSenha(senha, sal, VOLTAS);
    const dados = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: emBytes(REPO) }, chave, emBytes(JSON.stringify(segredo)));
    guardar(ERROS_DE_SENHA, null);
    return guardar(COFRE, { v: 1, voltas: VOLTAS, sal: paraB64(sal), iv: paraB64(iv), dados: paraB64(new Uint8Array(dados)) });
  }

  // Devolve o segredo, ou null se a senha estiver errada.
  async function abrirCofre(senha) {
    const c = guardado(COFRE);
    const chave = await chaveDaSenha(senha, deB64(c.sal), c.voltas);
    try {
      const aberto = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: deB64(c.iv), additionalData: emBytes(REPO) }, chave, deB64(c.dados));
      return JSON.parse(new TextDecoder().decode(aberto));
    } catch { return null; }
  }

  function esquecerAparelho() {
    for (const chave of [COFRE, ERROS_DE_SENHA]) guardar(chave, null);
    Object.assign(estado, { chave: '', login: '', autor: null, base: null, ultima: null });
  }

  function recomecar() { esquecerAparelho(); mostrar(verPrimeiroAcesso()); }

  function trancar(motivo) {
    if (!estado.chave) return;
    Object.assign(estado, { chave: '', autor: null, base: null });
    rotear();
    if (motivo) V.avisar(motivo);
  }

  function senhaFraca(senha) {
    const s = semAcento(senha).toLowerCase();
    const letras = (t) => semAcento(t).toLowerCase().replace(/[^a-z]/g, '');
    if (senha.length < 10) return 'Use pelo menos 10 letras ou números.';
    if (/^[\d\s./-]+$/.test(s)) return 'Só com números é fácil de adivinhar. Misture letras.';
    // Uma palavra dessas com números do lado é o que os programas de invasão tentam primeiro.
    if (new Set(s).size < 5 || /^(senha|password|qwerty|asdfg|abcdef)/.test(s) || SENHAS_COMUNS.test(letras(senha))) return 'Esta senha é fácil de adivinhar. Escolha outra.';
    const nomes = [CONTA, (document.querySelector('.marca') || {}).textContent].map(letras).filter((n) => n.length > 3);
    if (nomes.includes(letras(senha))) return 'Não use o nome do site como senha.';
    return '';
  }

  const diasDaChave = () => (estado.criada ? DIAS_DA_CHAVE - Math.floor((Date.now() - new Date(estado.criada)) / 864e5) : 999);


  // ================================================================ GitHub

  class Falha extends Error {
    constructor(tipo, mensagem, codigo = 0) { super(mensagem); this.tipo = tipo; this.codigo = codigo; }
  }

  async function pedirUmaVez(metodo, caminho, corpo, { cru = false, chave = estado.chave } = {}) {
    const cabecalhos = { Accept: cru ? 'application/vnd.github.raw+json' : 'application/vnd.github+json', 'X-GitHub-Api-Version': VERSAO_DA_API };
    if (chave) cabecalhos.Authorization = 'Bearer ' + chave;
    if (corpo) cabecalhos['Content-Type'] = 'application/json';
    const parar = new AbortController();
    const relogio = setTimeout(() => parar.abort(), 60000);
    let r, dados;
    try {
      r = await fetch(API + caminho, { method: metodo, headers: cabecalhos, body: corpo ? JSON.stringify(corpo) : undefined,
        cache: 'no-store', credentials: 'omit', signal: parar.signal });
      if (cru && r.ok) return await r.blob();
      const texto = await r.text();
      try { dados = texto ? JSON.parse(texto) : null; } catch { dados = null; }
    } catch {
      throw new Falha('rede', 'Não consegui falar com o GitHub. Veja se a internet está funcionando e tente de novo.');
    } finally {
      clearTimeout(relogio);
    }
    if (r.ok) return dados;
    const detalhe = (dados && dados.message) || '';
    if (r.status === 401) throw new Falha('chave', 'A chave do GitHub guardada aqui não vale mais.', 401);
    if (r.status === 429 || (r.status === 403 && (r.headers.get('x-ratelimit-remaining') === '0' || /rate limit/i.test(detalhe)))) {
      throw new Falha('limite', 'O GitHub pediu para esperar um pouco. Tente de novo daqui a alguns minutos.', r.status);
    }
    if (r.status === 410) throw new Falha('velho', 'O painel ficou antigo para o GitHub. Peça para quem fez o site atualizar o painel.', 410);
    if (r.status >= 500) throw new Falha('github', 'O GitHub está com problema agora. Tente de novo daqui a pouco.', r.status);
    throw new Falha('pedido', `O GitHub não aceitou o pedido (${r.status}${detalhe ? ': ' + detalhe : ''}).`, r.status);
  }

  async function pedir(metodo, caminho, corpo, opcoes) {
    try {
      return await pedirUmaVez(metodo, caminho, corpo, opcoes);
    } catch (erro) {
      // Só leitura pode ser repetida sem risco de gravar duas vezes.
      if (metodo !== 'GET' || (erro.tipo !== 'rede' && erro.tipo !== 'github')) throw erro;
      await dormir(1200);
      return pedirUmaVez(metodo, caminho, corpo, opcoes);
    }
  }

  const noRepo = (resto) => `/repos/${REPO}${resto}`;

  async function lerVersao(sha) {
    const commit = await pedir('GET', noRepo(`/git/commits/${sha}`));
    const arvore = await pedir('GET', noRepo(`/git/trees/${commit.tree.sha}?recursive=1`));
    const arquivos = new Map(arvore.tree.filter((i) => i.type === 'blob').map((i) => [i.path, i.sha]));
    if (!arquivos.has(DADOS)) throw new Falha('dados', 'Esta versão não tem os dados do site.');
    const blob = await pedir('GET', noRepo(`/git/blobs/${arquivos.get(DADOS)}`));
    const texto = new TextDecoder().decode(deB64(blob.content));
    let dados;
    try { dados = JSON.parse(texto); } catch { dados = null; }
    if (!dados || !dados.site || !Array.isArray(dados.campanhas)) throw new Falha('dados', 'Os dados do site estão com defeito. Fale com quem fez o site.');
    return { sha, arvore: commit.tree.sha, arquivos, texto, dados, quando: commit.committer.date, mensagem: commit.message };
  }

  async function carregar() {
    const ref = await pedir('GET', noRepo(`/git/ref/heads/${RAMO}`));
    const sha = ref.object.sha;
    // Logo depois de gravar, o GitHub às vezes ainda responde com a versão de antes.
    const atrasado = estado.base && sha === estado.anterior && Date.now() - estado.enviadoEm < 60000;
    if (!estado.base || (estado.base.sha !== sha && !atrasado)) estado.base = await lerVersao(sha);
    return estado.base;
  }

  // ---- servidor de pagamentos (servidor/pagamentos.js): é ele que faz e confere o PIX automático

  const noServidor = (endereco, caminho, dados) => V.pedirAoServidor(PAGAMENTOS || endereco, caminho, dados);

  // Pergunta quanto o PIX automático somou. Não espera muito: sem resposta, continua valendo o que já se sabia.
  async function buscarTotais(site) {
    const p = ligacao(site);
    const r = p && await Promise.race([noServidor(lerServidor(p.servidor), '/totais').catch(() => null), dormir(6000)]);
    if (!r || !r.totais || typeof r.totais !== 'object') return false;
    const serve = ([, par]) => Array.isArray(par) && par.length === 2 && par.every((n) => Number.isSafeInteger(n) && n >= 0);
    Object.assign(estado, { totais: Object.fromEntries(Object.entries(r.totais).filter(serve)), totaisEm: Date.now() });
    return true;
  }

  // [centavos, doações] que o PIX automático somou: do servidor ou, sem ele, da última publicação.
  function somado(c, totais = estado.totais) {
    if (!c.mercadopago) return [0, 0];
    return totais[c.id] || [Math.round((Number(c.mercadopago.valor) || 0) * 100), Number(c.mercadopago.doacoes) || 0];
  }
  const arrecadado = (c) => centavos((Number(c.arrecadado) || 0) + somado(c)[0] / 100);
  const quantasDoacoes = (c) => (Number(c.doacoes) || 0) + somado(c)[1];

  // Leva o total de agora junto com qualquer mudança. É ele que a página mostra enquanto o servidor não responde.
  async function anotarTotais(dados) {
    const quais = dados.campanhas.filter((c) => c.mercadopago);
    if (!quais.length || !await buscarTotais(dados.site)) return;
    for (const c of quais) {
      const [soma, doacoes] = somado(c);
      Object.assign(c.mercadopago, { valor: soma / 100, doacoes, em: diaIso(new Date()) });
    }
  }

  const emTexto = (dados) => JSON.stringify(dados, null, 2) + '\n';

  // Grava uma versão nova. aplicar(dados) muda os dados; fotos = [{ caminho, b64 } ou { caminho, sha }].
  async function enviar({ mensagem, aplicar, fotos = [], igual = false, andamento = () => {} }) {
    for (let vez = 1; ; vez++) {
      andamento('Conferindo…');
      const base = await carregar();
      const dados = JSON.parse(base.texto);
      if (aplicar) aplicar(dados);
      let texto = aplicar ? emTexto(dados) : base.texto;
      if (texto !== base.texto) {
        await anotarTotais(dados);
        texto = emTexto(dados);
      }
      const itens = [];
      const arquivos = new Map(base.arquivos);
      for (const foto of fotos) {
        if (arquivos.get(foto.caminho) === (foto.sha || '-')) continue;
        if (!foto.sha) {
          andamento('Mandando a foto…');
          foto.sha = (await pedir('POST', noRepo('/git/blobs'), { content: foto.b64, encoding: 'base64' })).sha;
        }
        arquivos.set(foto.caminho, foto.sha);
        itens.push({ path: foto.caminho, mode: '100644', type: 'blob', sha: foto.sha });
      }
      const usadas = fotosUsadas(dados);
      for (const caminho of base.arquivos.keys()) {
        if (!FOTO_DE_VAQUINHA.test(caminho) || usadas.has(caminho)) continue;
        arquivos.delete(caminho);
        itens.push({ path: caminho, mode: '100644', type: 'blob', sha: null });
      }
      if (texto !== base.texto) {
        const blob = await pedir('POST', noRepo('/git/blobs'), { content: texto, encoding: 'utf-8' });
        arquivos.set(DADOS, blob.sha);
        itens.push({ path: DADOS, mode: '100644', type: 'blob', sha: blob.sha });
      }
      if (!itens.length && !igual) return null;
      andamento('Gravando…');
      const arvore = itens.length ? (await pedir('POST', noRepo('/git/trees'), { base_tree: base.arvore, tree: itens })).sha : base.arvore;
      const autor = { ...estado.autor, date: new Date().toISOString().replace(/\.\d+Z$/, 'Z') };
      const commit = await pedir('POST', noRepo('/git/commits'), { message: mensagem, tree: arvore, parents: [base.sha], author: autor, committer: autor });
      try {
        await pedir('PATCH', noRepo(`/git/refs/heads/${RAMO}`), { sha: commit.sha, force: false });
      } catch (erro) {
        // Alguém gravou no meio do caminho: lê de novo e junta as duas mudanças.
        if ((erro.codigo === 422 || erro.codigo === 409) && vez < 4) { await dormir(700 * vez); continue; }
        throw erro;
      }
      Object.assign(estado, { anterior: base.sha, enviadoEm: Date.now(),
        base: { sha: commit.sha, arvore, arquivos, texto, dados, quando: autor.date, mensagem } });
      return commit.sha;
    }
  }

  // As publicações do site que o GitHub conhece, da mais nova para a mais antiga.
  async function rodadas(filtro) {
    const lista = (await pedir('GET', noRepo(`/actions/runs?${filtro}&per_page=30`))).workflow_runs || [];
    return lista.filter((r) => r.event !== 'schedule' && String(r.path || '').split('@')[0] === FLUXO).sort((a, b) => b.id - a.id);
  }
  const paginaDaRodada = (r) => `${GITHUB}/${REPO}/actions/runs/${r.id}`;

  // Em que pé está a publicação de uma versão.
  async function situacao(sha) {
    const [rodada] = await rodadas(`head_sha=${sha}`);
    if (!rodada) return { fase: 'fila', link: `${GITHUB}/${REPO}/actions` };
    const s = { fase: 'montando', link: paginaDaRodada(rodada), itens: [], erros: [] };
    if (['pending', 'queued', 'requested'].includes(rodada.status)) {
      // Uma publicação anterior, parada à espera de confirmação, pode segurar a fila.
      const outra = (await rodadas('status=waiting')).find((r) => r.id < rodada.id);
      return outra ? { ...s, fase: 'presa', link: paginaDaRodada(outra) } : { ...s, fase: 'fila' };
    }
    if (rodada.status === 'completed' && rodada.conclusion === 'success') return { ...s, fase: 'no-ar' };
    if (rodada.status === 'completed' && rodada.conclusion === 'cancelled') return { ...s, fase: 'interrompida' };
    const { jobs = [] } = await pedir('GET', noRepo(`/actions/runs/${rodada.id}/jobs?per_page=30`));
    const tarefa = (nome) => jobs.find((j) => j.name === nome) || {};
    const montar = tarefa('Conferir e montar'), confirmar = tarefa('Confirmar'), colocar = tarefa('Colocar no ar');
    if (rodada.status === 'waiting' || confirmar.status === 'waiting') s.fase = 'espera';
    else if (rodada.status === 'completed') s.fase = confirmar.conclusion === 'failure' ? 'recusada' : 'erro';
    else if (colocar.status === 'in_progress') s.fase = 'publicando';
    if ((s.fase === 'espera' || s.fase === 'erro') && montar.id) {
      const caminho = noRepo(`/check-runs/${montar.id}/annotations?per_page=50`);
      let notas = [];
      try { notas = await pedir('GET', caminho); } catch {
        try { notas = await pedir('GET', caminho, null, { chave: '' }); } catch { /* fica só o link */ }
      }
      const linhas = (titulo) => notas.filter((n) => n.title === titulo).flatMap((n) => String(n.message).split('\n')).map(limpo).filter(Boolean);
      s.itens = linhas('Confirmar');
      s.erros = linhas('Corrigir');
    }
    return s;
  }

  async function versaoNoAr() {
    const lista = await pedir('GET', noRepo('/deployments?environment=github-pages&per_page=10'));
    for (const d of lista) {
      const passos = await pedir('GET', noRepo(`/deployments/${d.id}/statuses?per_page=1`));
      if (passos[0] && passos[0].state === 'success') return d.sha;
    }
    return '';
  }


  // ================================================================ peças da tela

  function botao(rotulo, { icone: figura, depois, classe = 'botao-fantasma', ...props } = {}) {
    return h('button.botao', { type: 'button', class: classe, ...props }, figura && icone(figura), h('span', null, rotulo), depois && icone(depois));
  }
  function linkFora(rotulo, href, { icone: figura = 'abrir', classe = 'botao-fantasma', ...props } = {}) {
    return h('a.botao', { class: classe, href, target: '_blank', rel: 'noopener', ...props }, h('span', null, rotulo), icone(figura));
  }
  const caixaIcone = (nome, classe) => h('span.icone-caixa', { class: classe }, icone(nome));
  const passo = (n, nome, ...conteudo) => h('li.pn-passo', null, h('span.pn-passo-numero', { 'aria-hidden': 'true' }, String(n)),
    h('div.pn-passo-corpo', null, h('h2', null, nome), conteudo));
  const girando = () => h('span.pn-gira', { 'aria-hidden': 'true' });
  const titulo = (texto) => h('h1', { tabindex: '-1' }, texto);

  function mostrar(...conteudo) {
    limpezas.forEach((f) => f());
    limpezas = [];
    trocar(tela, conteudo);
    paraLigar.splice(0).forEach((f) => f());
    window.scrollTo({ top: 0, behavior: 'instant' });
    const alvo = tela.querySelector('[autofocus]') || tela.querySelector('h1');
    if (alvo) alvo.focus({ preventScroll: true });
    trocar(topo, estado.chave && h('button.botao-mini', { type: 'button', onclick: () => trancar('Painel trancado.') }, icone('cadeado'), h('span', null, 'Sair')));
  }

  const carregando = (texto = 'Carregando…') => h('p.pn-carregando', { role: 'status' }, girando(), h('span', null, texto));

  function voltarPara(rota, rotulo = 'Voltar') {
    return h('a.voltar', { href: '#' + rota }, icone('voltar'), h('span', null, rotulo));
  }

  // Janela por cima da tela. montar(fechar) devolve o conteúdo; a promessa devolve o que foi passado a fechar().
  function janela(nome, montar, { classe } = {}) {
    return new Promise((responder) => {
      const fechar = (valor) => { responder(valor); if (d.open) d.close(); };
      const caixa = h('div.dialogo-caixa');
      const d = h('dialog.dialogo', { class: classe, 'aria-labelledby': 'pn-nome-da-janela' }, caixa);
      por(caixa, [h('div.dialogo-alca', { 'aria-hidden': 'true' }),
        h('header.dialogo-topo', null, h('h2.pn-janela-nome', { id: 'pn-nome-da-janela', tabindex: '-1' }, nome),
          h('button.fechar', { type: 'button', 'aria-label': 'Fechar', onclick: () => fechar() }, icone('fechar'))),
        montar(fechar, d)]);
      d.addEventListener('close', () => {
        responder(undefined);
        d.remove();
        if (!document.querySelector('dialog[open]')) document.documentElement.classList.remove('travado');
      });
      let fora = false;
      d.addEventListener('pointerdown', (ev) => { fora = ev.target === d; });
      d.addEventListener('click', (ev) => { if (ev.target === d && fora) fechar(); });
      document.body.append(d);
      document.documentElement.classList.add('travado');
      d.showModal();
      (d.querySelector('[autofocus]') || d.querySelector('h2')).focus({ preventScroll: true });
    });
  }

  function perguntar(nome, texto, { sim, nao = 'Voltar', perigo = false }) {
    return janela(nome, (fechar) => [
      [].concat(texto).map((t) => h('p', null, typeof t === 'string' ? frase(t) : t)),
      h('div.pn-botoes', null, botao(sim, { classe: perigo ? 'pn-perigo' : 'botao-cheio', onclick: () => fechar(true) }),
        botao(nao, { onclick: () => fechar(false) }))]);
  }

  function mostrarFalha(erro) {
    if (erro.tipo === 'chave') { mostrar(verChaveVencida()); return; }
    if (!erro.tipo) console.error(erro);
    const texto = erro.tipo ? erro.message : `O painel encontrou um problema: ${erro.message}`;
    janela('Não deu certo', (fechar) => [h('p', null, texto),
      h('p.dica', null, 'Nada se perdeu: o que você digitou no formulário fica guardado neste aparelho.'),
      h('div.pn-botoes', null, botao('Entendi', { classe: 'botao-cheio', onclick: () => fechar() }))]);
  }

  // Roda uma tarefa com o botão ocupado, sem deixar tocar duas vezes.
  async function comBotao(b, tarefa) {
    if (b.disabled) return undefined;
    const rotulo = b.querySelector('span');
    const antes = rotulo.textContent;
    const roda = girando();
    b.disabled = true;
    b.setAttribute('aria-busy', 'true');
    b.prepend(roda);
    try {
      return await tarefa((texto) => { rotulo.textContent = texto; });
    } catch (erro) {
      mostrarFalha(erro);
      return undefined;
    } finally {
      roda.remove();
      b.disabled = false;
      b.removeAttribute('aria-busy');
      rotulo.textContent = antes;
    }
  }

  let conta = 0;
  // Um campo do formulário: rótulo, entrada, dica e erro sempre no mesmo lugar.
  function campo(rotulo, { dica, valor = '', linhas, paragrafos, opcoes, dinheiro, max, opcional, ...props } = {}) {
    const id = `pn-c${++conta}`;
    let entrada;
    if (opcoes) entrada = h('select.pn-entrada', { id, ...props }, opcoes.map((o) => h('option', { value: o }, o || 'Escolha')));
    else if (linhas) entrada = h('textarea.pn-entrada', { id, rows: linhas, maxlength: max, ...props });
    else entrada = h('input.pn-entrada', { id, type: 'text', maxlength: max, autocomplete: 'off', inputmode: dinheiro && 'decimal', ...props });
    entrada.value = valor;
    const nota = h('p.dica', { id: id + '-d', hidden: !dica }, dica);
    const erro = h('p.dica.erro', { id: id + '-e', hidden: true, role: 'alert' });
    const contador = max > 20 ? h('span.pn-contador', { 'aria-hidden': 'true' }) : null;
    entrada.setAttribute('aria-describedby', `${id}-d ${id}-e`);
    const crescer = () => { if (linhas > 1) { entrada.style.height = 'auto'; entrada.style.height = `${entrada.scrollHeight + 4}px`; } };
    const contar = () => { if (contador) contador.textContent = entrada.value.length > max * 0.7 ? `${entrada.value.length}/${max}` : ''; };
    const c = {
      entrada,
      el: h('div.pn-campo', null,
        h('label.pn-rotulo', { for: id }, h('span', null, rotulo), opcional && h('small', null, 'opcional'), contador),
        dinheiro ? h('div.input-dinheiro', null, h('span', { 'aria-hidden': 'true' }, 'R$'), entrada) : entrada, nota, erro),
      get valor() { return paragrafos ? entrada.value.replace(/\r/g, '').trim() : limpo(entrada.value); },
      set valor(v) { entrada.value = v; crescer(); contar(); },
      get numero() { return V.lerValor(entrada.value); },
      errar(texto) {
        erro.hidden = !texto;
        erro.textContent = texto || '';
        nota.hidden = !!texto || !nota.textContent;
        if (texto) entrada.setAttribute('aria-invalid', 'true'); else entrada.removeAttribute('aria-invalid');
        return !texto;
      },
      dizer(texto) { nota.textContent = texto || ''; nota.hidden = !texto; },
      ajustar: () => { crescer(); contar(); },
    };
    entrada.addEventListener('input', () => { c.errar(''); crescer(); contar(); });
    if (dinheiro) {
      entrada.classList.remove('pn-entrada');
      entrada.addEventListener('blur', () => { if (limpo(entrada.value)) entrada.value = numero(c.numero); });
    }
    requestAnimationFrame(c.ajustar);
    return c;
  }

  function levarAoErro(campos) {
    const ruim = campos.find((c) => c);
    if (!ruim) return;
    const alvo = ruim.entrada || ruim;
    alvo.scrollIntoView({ block: 'center', behavior: 'smooth' });
    alvo.focus({ preventScroll: true });
  }

  const porcento = (c) => (c.meta > 0 ? Math.max(0, arrecadado(c) / c.meta * 100) : 0);
  const textoPorcento = (p) => `${numero(p, 1).replace(/,0$/, '')}%`;
  function barra(p, grande) {
    const largura = p <= 0 ? 0 : Math.min(100, Math.max(1, Math.round(p)));
    return h('div.barra', { class: grande && 'barra-grande', role: 'progressbar', 'aria-label': 'Parte da meta já arrecadada', 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuenow': largura },
      h(`span.w-${largura}`));
  }

  const TIPOS = { jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp', svg: 'image/svg+xml', gif: 'image/gif' };
  async function enderecoDaFoto(caminho, base) {
    const blob = await pedir('GET', noRepo(`/git/blobs/${base.arquivos.get(caminho)}`), null, { cru: true });
    const url = URL.createObjectURL(new Blob([blob], { type: TIPOS[caminho.split('.').pop().toLowerCase()] || 'image/jpeg' }));
    fotosDaqui.set(caminho, url);
    return url;
  }
  function foto(caminho, base, alt = '') {
    const c = semBarra(caminho);
    const img = h('img', { alt, width: 1200, height: 675, decoding: 'async' });
    if (!/^img\/[A-Za-z0-9._/-]+$/.test(c)) return img;
    img.addEventListener('error', async () => {
      // O site ainda não tem esta foto: busca direto do GitHub.
      if (fotosDaqui.has(c) || !base.arquivos.has(c) || !estado.chave) return;
      try { img.src = await enderecoDaFoto(c, base); } catch { /* fica sem a miniatura */ }
    });
    img.src = fotosDaqui.get(c) || '../' + c;
    return img;
  }

  const linkDaVaquinha = (id) => `${OFICIAL || new URL('../', location.href).href}c/${id}/`;
  const linkDoWhatsapp = (c) => 'https://wa.me/?text=' + encodeURIComponent(`${c.titulo}. Conheça a história e ajude: ${linkDaVaquinha(c.id)}`);


  // ================================================================ telas de entrada

  // Nenhuma página do site leva até aqui: o cliente precisa ter este endereço guardado.
  const ENDERECO_DO_PAINEL = location.origin + location.pathname.replace(/index\.html$/, '');

  function verDesligado() {
    return h('section.pn-porta', null, caixaIcone('info'), titulo('O painel ainda não está ligado'),
      h('p', null, 'Ele começa a funcionar quando o site estiver publicado no GitHub.'),
      h('p', null, h('a', { href: '../' }, 'Ver o site')));
  }

  function verCopia() {
    return h('section.pn-porta', null, caixaIcone('alerta', 'pn-caixa-alerta'), titulo('Este não é o painel verdadeiro'),
      h('p', null, 'Não digite a sua chave nem a sua senha aqui. Feche esta página e abra o painel pelo endereço que você guardou.'),
      OFICIAL && h('p', null, 'O site verdadeiro é ', h('a', { href: OFICIAL, target: '_top', rel: 'noopener' }, OFICIAL.replace(/^https:\/\/|\/$/g, '')), '.'));
  }

  function verChaveVencida() {
    return h('section.pn-porta', null, caixaIcone('chave', 'pn-caixa-alerta'), titulo('A chave do GitHub não vale mais'),
      h('p', null, 'Ela venceu ou foi apagada. O site continua no ar e o que você começou a escrever está guardado.'),
      h('p', null, 'Para voltar a mexer nas vaquinhas, crie outra chave. É igual à primeira vez.'),
      h('div.pn-botoes', null, botao('Criar outra chave', { classe: 'botao-cheio', onclick: recomecar }), botao('Tentar de novo', { onclick: rotear })));
  }

  const paginaDaChave = () => {
    const p = new URLSearchParams({ name: `Painel ${NOME}`.slice(0, 40), description: 'Chave do painel do site. Só mexe neste site.',
      target_name: CONTA, expires_in: String(DIAS_DA_CHAVE), contents: 'write', actions: 'read' });
    return `${GITHUB}/settings/personal-access-tokens/new?${p}`;
  };
  const CHAVES_CRIADAS = `${GITHUB}/settings/personal-access-tokens`;

  // Confere se a chave é do tipo certo e se consegue gravar no repositório do site.
  async function testarChave(texto) {
    const chave = (/github_pat_[A-Za-z0-9_]{20,}/.exec(texto) || [])[0];
    if (!chave) {
      throw new Falha('campo', /\bgh[pousr]_/.test(texto)
        ? 'Esta chave é do tipo antigo, que abre a conta inteira. Crie outra pelo botão do passo 1.'
        : 'A chave começa com github_pat_. Copie de novo, inteira, e cole aqui.');
    }
    const opcoes = { chave };
    let eu;
    try { eu = await pedir('GET', '/user', null, opcoes); } catch (erro) {
      if (erro.tipo === 'chave') throw new Falha('campo', 'O GitHub não reconheceu esta chave. Copie de novo, inteira, e cole aqui.');
      throw erro;
    }
    try {
      await pedir('POST', noRepo('/git/blobs'), { content: 'teste do painel', encoding: 'utf-8' }, opcoes);
    } catch (erro) {
      if (erro.codigo !== 403 && erro.codigo !== 404) throw erro;
      throw new Falha('campo', eu.login.toLowerCase() !== CONTA.toLowerCase()
        ? `Esta chave é da conta ${eu.login}, e o site é da conta ${CONTA}. Entre na conta certa e crie outra.`
        : `Esta chave não consegue mexer no site. Crie outra e, em Repository access, marque Only select repositories e escolha ${NOME_DO_REPO}.`);
    }
    return { chave, login: eu.login, id: eu.id, criada: new Date().toISOString() };
  }

  function destrancar(segredo) {
    Object.assign(estado, { chave: segredo.chave, login: segredo.login, criada: segredo.criada, toque: Date.now(),
      // Com este e-mail o GitHub liga a mudança à conta sem mostrar o e-mail verdadeiro para todo mundo.
      autor: { name: segredo.login, email: `${segredo.id}+${segredo.login}@users.noreply.github.com` } });
  }

  function verPrimeiroAcesso() {
    let segredo = null;
    const daApple = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    const chave = campo('Chave do GitHub', { placeholder: 'github_pat_…', spellcheck: 'false', autocapitalize: 'off', dica: 'Cole aqui o código que você copiou.' });
    const senha = campo('Senha do painel', { type: 'password', autocomplete: 'new-password', dica: 'Pelo menos 10 letras ou números. Três palavras que só você sabe funcionam bem.' });
    const repetir = campo('Repita a senha', { type: 'password', autocomplete: 'new-password' });
    const segundo = passo(2, 'Cole a chave aqui', h('form', { novalidate: true, onsubmit: conferir }, chave.el,
      h('div.pn-botoes', null, botao('Conferir a chave', { type: 'submit', classe: 'botao-cheio' }))));
    const terceiro = passo(3, 'Crie a senha do painel',
      h('p', null, 'É ela que você vai digitar para entrar neste aparelho.'),
      h('form', { novalidate: true, onsubmit: criar }, h('input', { type: 'text', autocomplete: 'username', value: `Painel ${NOME}`, hidden: true, tabindex: '-1' }),
        senha.el, repetir.el, h('div.pn-botoes', null, botao('Entrar no painel', { type: 'submit', classe: 'botao-cheio' }))));
    terceiro.classList.add('pn-passo-fechado');

    async function conferir(ev) {
      ev.preventDefault();
      await comBotao(ev.target.querySelector('button'), async (dizer) => {
        dizer('Conferindo…');
        try { segredo = await testarChave(chave.entrada.value); } catch (erro) {
          if (erro.tipo !== 'campo') throw erro;
          chave.errar(erro.message);
          chave.entrada.focus();
          return;
        }
        chave.valor = '';
        trocar(segundo.querySelector('.pn-passo-corpo'), h('h2', null, 'Chave conferida'),
          h('p.pn-certo', null, icone('check'), h('span', null, `Ela funciona com o site da conta ${segredo.login}.`)));
        segundo.classList.add('pn-passo-feito');
        terceiro.classList.remove('pn-passo-fechado');
        senha.entrada.focus();
      });
    }

    async function criar(ev) {
      ev.preventDefault();
      if (!segredo) { chave.errar('Primeiro cole a chave do GitHub.'); chave.entrada.focus(); return; }
      if (!senha.errar(senhaFraca(senha.entrada.value))) { senha.entrada.focus(); return; }
      if (!repetir.errar(repetir.entrada.value === senha.entrada.value ? '' : 'As duas senhas estão diferentes.')) { repetir.entrada.focus(); return; }
      await comBotao(ev.target.querySelector('button'), async (dizer) => {
        dizer('Guardando…');
        if (!await fecharCofre(senha.entrada.value, segredo)) {
          throw new Falha('guardar', 'Este navegador não está guardando dados. Se a janela for anônima, abra o painel numa janela normal.');
        }
        if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});
        destrancar(segredo);
        rotear();
      });
    }

    return h('section.pn-porta.pn-porta-larga', null, caixaIcone('chave'), titulo('Ligar este aparelho ao site'),
      h('p', null, 'Só precisa fazer isto uma vez em cada celular ou computador.'),
      !daApple && h('p', null, 'Salve esta página nos favoritos: o site não tem botão para o painel.'),
      daApple && !navigator.standalone && h('div.pn-nota', null, icone('info'), h('p', null, frase('**No iPhone, comece por aqui:** toque em Compartilhar e em **Adicionar à Tela de Início**. Depois abra o painel pelo ícone novo e faça os passos por lá. Sem isso, o iPhone apaga a sua chave quando você passa uns dias sem entrar.'))),
      h('ol.pn-passos', null,
        passo(1, 'Crie a chave no GitHub',
          h('p', null, 'A chave é um código comprido que deixa este painel mexer só no seu site.'),
          h('ol.pn-lista', null,
            h('li', null, frase('Abra o GitHub pelo botão abaixo e entre com a conta '), h('strong', null, CONTA), '.'),
            h('li', null, frase('Em **Repository access**, marque **Only select repositories** e escolha '), h('strong', null, NOME_DO_REPO), '.'),
            h('li', null, frase('Não mude mais nada. No fim da página, toque em **Generate token** e confirme.')),
            h('li', null, frase('Copie o código que aparece. Ele começa com **github_pat_**.'))),
          h('div.pn-botoes', null, linkFora('Abrir o GitHub', paginaDaChave(), { classe: 'botao-cheio' }))),
        segundo, terceiro),
      h('p.dica', null, 'Ninguém precisa saber a sua chave nem a sua senha: nem o banco, nem o GitHub, nem quem fez o site.'));
  }

  function verEntrada() {
    const senha = campo('Senha do painel', { type: 'password', autocomplete: 'current-password', autofocus: true });
    const olho = h('button.pn-olho', { type: 'button', 'aria-label': 'Mostrar a senha', 'aria-pressed': 'false', onclick: () => {
      const ver = senha.entrada.type === 'password';
      senha.entrada.type = ver ? 'text' : 'password';
      olho.setAttribute('aria-pressed', String(ver));
      senha.entrada.focus();
    } }, icone('olho'));
    const moldura = h('div.pn-com-olho');
    senha.entrada.before(moldura);
    moldura.append(senha.entrada, olho);

    async function entrar(ev) {
      ev.preventDefault();
      const erros = guardado(ERROS_DE_SENHA) || { n: 0, ate: 0 };
      const falta = Math.ceil((erros.ate - Date.now()) / 1000);
      if (falta > 0) { senha.errar(`Espere ${falta > 60 ? `${Math.ceil(falta / 60)} minutos` : `${falta} segundos`} para tentar de novo.`); return; }
      if (!senha.entrada.value) { senha.errar('Digite a senha.'); senha.entrada.focus(); return; }
      await comBotao(ev.target.querySelector('.botao'), async (dizer) => {
        dizer('Abrindo…');
        const segredo = await abrirCofre(senha.entrada.value);
        if (segredo) {
          guardar(ERROS_DE_SENHA, null);
          destrancar(segredo);
          rotear();
          return;
        }
        erros.n += 1;
        if (erros.n >= 10) {
          esquecerAparelho();
          mostrar(h('section.pn-porta', null, caixaIcone('alerta', 'pn-caixa-alerta'), titulo('A chave foi apagada deste aparelho'),
            h('p', null, 'Foram 10 senhas erradas. Por segurança, é preciso fazer o primeiro acesso de novo. O site e as vaquinhas continuam iguais.'),
            h('div.pn-botoes', null, botao('Fazer o primeiro acesso', { classe: 'botao-cheio', onclick: recomecar }))));
          return;
        }
        if (erros.n >= 5) erros.ate = Date.now() + 30000 * 2 ** (erros.n - 5);
        guardar(ERROS_DE_SENHA, erros);
        senha.valor = '';
        senha.errar(erros.n >= 5 ? `Senha errada. Mais ${10 - erros.n} erros e a chave guardada aqui é apagada.` : 'Senha errada.');
        senha.entrada.focus();
      });
    }

    return h('section.pn-porta', null, caixaIcone('cadeado'), titulo('Entrar no painel'),
      h('p', null, `Aqui você cuida das vaquinhas do site ${NOME}.`),
      h('form', { novalidate: true, onsubmit: entrar }, h('input', { type: 'text', autocomplete: 'username', value: `Painel ${NOME}`, hidden: true, tabindex: '-1' }),
        senha.el, h('div.pn-botoes', null, botao('Entrar', { type: 'submit', classe: 'botao-cheio botao-grande' }))),
      h('p', null, h('button.link-botao', { type: 'button', onclick: async () => {
        const sim = await perguntar('Esqueceu a senha?', ['A senha só existe na sua cabeça: não dá para recuperar. Mas é fácil resolver: você cria outra chave no GitHub e outra senha aqui.',
          'Nada do site se perde.'], { sim: 'Fazer o primeiro acesso de novo' });
        if (sim) recomecar();
      } }, 'Esqueci a senha')));
  }


  // ================================================================ tela inicial

  async function verInicio() {
    const base = await carregar();
    const todas = base.dados.campanhas;
    const abertas = todas.filter(aberta), encerradas = todas.filter((c) => !aberta(c));
    const soExemplos = todas.length > 0 && todas.every(ehExemplo);
    const rascunho = lerRascunhos()[NOVA];
    const dias = diasDaChave();
    const ligado = ligacao(base.dados.site);
    const numeros = [];       // o que redesenhar em cada cartão quando o total muda
    const recados = h('div', { role: 'status' }), vigia = h('div', { role: 'status' });
    paraLigar.push(() => olharVigia(vigia).catch(() => 0));
    if (ligado) paraLigar.push(() => conhecerServidor(lerServidor(ligado.servidor)).then((s) => { trocar(recados, desviosDoPix(ligado, s)); }).catch(() => 0));
    const lista = (nome, itens) => itens.length > 0 && h('section', null, h('h2.pn-secao', null, nome), h('div.pn-vaqs', null, itens.map((c) => cartao(c, base, numeros))));
    if (ligado && todas.some((c) => c.mercadopago)) {
      paraLigar.push(() => {
        const atualizar = async () => {
          if (document.hidden) return;
          await buscarTotais(base.dados.site);
          numeros.forEach((f) => f());
        };
        const relogio = setInterval(atualizar, 30000);
        limpezas.push(() => clearInterval(relogio));
        atualizar();
      });
    }

    return [
      h('div.pn-cabeca', null, titulo('Suas vaquinhas'), h('a.botao.botao-cheio', { href: '#nova' }, icone('mais'), h('span', null, 'Nova vaquinha'))),
      h('div.pn-colunas', null,
        h('div.pn-principal', null,
          recados,
          quadroDaPublicacao(base),
          vigia,
          dias <= 15 && h('div.pn-nota', null, icone('chave'), h('div', null,
            h('p', null, frase(`**A sua chave do GitHub vence ${dias > 1 ? `em ${dias} dias` : 'hoje ou amanhã'}.** Crie outra para o painel não parar.`)),
            botao('Trocar a chave agora', { classe: 'botao-fantasma botao-pequeno', onclick: async () => {
              if (await perguntar('Trocar a chave', 'Você cria outra chave no GitHub e outra senha para este aparelho. O site continua igual.', { sim: 'Trocar agora' })) recomecar();
            } }))),
          rascunho && h('div.pn-nota', null, icone('lapis'), h('div', null,
            h('p', null, 'Você começou uma vaquinha e não publicou: ', h('strong', null, rascunho.campos.titulo || 'sem título ainda'), '.'),
            h('div.pn-botoes', null, h('a.botao.botao-fantasma.botao-pequeno', { href: '#nova' }, h('span', null, 'Continuar')),
              botao('Jogar fora', { classe: 'botao-fantasma botao-pequeno', onclick: async () => {
                if (await perguntar('Jogar fora o rascunho?', 'O que você escreveu nesta vaquinha se perde.', { sim: 'Jogar fora', perigo: true })) { apagarRascunho(NOVA); rotear(); }
              } })))),
          !ligado && h('div.pn-nota', null, icone('qr'), h('div', null,
            h('p', null, frase('**O PIX automático ainda não está ligado.** Com ele, o site confirma cada doação e soma sozinho.')),
            h('a.botao.botao-fantasma.botao-pequeno', { href: '#pix-automatico' }, h('span', null, 'Ligar o PIX automático')))),
          soExemplos && h('div.pn-nota', null, icone('info'), h('p', null, frase('Estas são só **exemplos**, para você ver como fica. Elas não recebem dinheiro e saem sozinhas quando você publicar a primeira vaquinha de verdade.'))),
          !todas.length && h('div.vazio-cartao', null, caixaIcone('coracao'), h('p', null, frase('**Nenhuma vaquinha ainda.** Toque em Nova vaquinha para começar.'))),
          lista('Abertas', abertas), lista('Encerradas', encerradas)),
        h('nav.pn-atalhos', { 'aria-label': 'Mais' },
          atalho('pix-automatico', 'qr', 'PIX automático', ligado ? `Ligado na conta de ${ligado.titular}` : 'Ainda não está ligado'),
          atalho('site', 'ajustes', 'Dados do site', 'Nome, frase de abertura e contatos'),
          atalho('historico', 'historico', 'Histórico', 'Veja o que mudou e volte atrás'),
          atalho('ajuda', 'ajuda', 'Ajuda', 'Dúvidas, celular perdido e golpes'),
          h('a.pn-atalho', { href: '../', target: '_blank', rel: 'noopener' }, caixaIcone('abrir'), h('span', null, h('strong', null, 'Ver o site'), h('small', null, 'Como as pessoas veem')))))];
  }

  // Quatro vezes por dia, o GitHub confere se o site no ar é igual ao publicado (o vigiar do publicar.yml). Se ele achar uma
  // diferença, ou se parar de conferir, o dono fica sabendo aqui, além do e-mail do GitHub.
  async function olharVigia(lugar) {
    const lista = (await pedir('GET', noRepo('/actions/runs?event=schedule&per_page=10'))).workflow_runs || [];
    const ultima = lista.find((r) => String(r.path || '').split('@')[0] === FLUXO && r.status === 'completed' && r.conclusion !== 'cancelled');
    if (!ultima) return;
    const quando = quandoFoi(ultima.created_at), parada = Date.now() - new Date(ultima.created_at) > 3 * 864e5;
    if (parada) {
      trocar(lugar, h('div.pn-nota', null, icone('alerta'), h('div', null,
        h('p', null, h('strong', null, 'A vigia do site está parada.'), ` A última conferência foi ${quando}. O GitHub desliga a vigia de um site que fica muito tempo sem mudanças.`),
        h('p', null, frase('Na página que abrir, toque em **Enable workflow**.')),
        linkFora('Ligar a vigia no GitHub', `${GITHUB}/${REPO}/actions/workflows/${FLUXO.split('/').pop()}`, { classe: 'botao-fantasma botao-pequeno' }))));
    } else if (ultima.conclusion !== 'success') {
      trocar(lugar, h('div.pn-nota', null, icone('alerta'), h('div', null,
        h('p', null, h('strong', null, 'A vigia achou um problema no site'), ` ${quando}. Veja o que ela escreveu e mostre para quem fez o site antes de divulgar mais.`),
        linkFora('Ver o que ela achou', paginaDaRodada(ultima), { classe: 'botao-fantasma botao-pequeno' }))));
    } else {
      trocar(lugar, h('p.pn-vigia', null, icone('escudo'), h('span', null, `Site conferido pelo GitHub ${quando}: igual ao que você publicou.`)));
    }
  }

  const atalho = (rota, figura, nome, texto) => h('a.pn-atalho', { href: '#' + rota }, caixaIcone(figura), h('span', null, h('strong', null, nome), h('small', null, texto)));

  function cartao(c, base, numeros) {
    const exemplo = ehExemplo(c), vivo = automatica(c) && aberta(c);
    const lugar = h('div');
    const mostrarNumeros = () => {
      const p = porcento(c), aMao = Number(c.arrecadado) || 0, em = (c.mercadopago && c.mercadopago.em) || '';
      const quando = vivo && Date.now() - estado.totaisEm < 60000 ? 'Total de agora' : `Total de ${dataBr(em > (c.atualizado_em || '') ? em : c.atualizado_em)}`;
      trocar(lugar, barra(p),
        h('p.pn-vaq-valor', null, h('strong', null, reais(arrecadado(c))), ` de ${reais(Number(c.meta) || 0)}`),
        h('p.pn-vaq-nota', null, `${textoPorcento(p)} da meta · ${plural(quantasDoacoes(c), 'doação', 'doações')}`, h('br'),
          quando, vivo && aMao > 0 && ` · ${reais(aMao)} somados à mão`));
    };
    mostrarNumeros();
    numeros.push(mostrarNumeros);
    return h('article.pn-vaq', null,
      h('div.pn-vaq-foto', null, foto(c.capa, base)),
      h('div.pn-vaq-corpo', null,
        h('h3', null, c.titulo),
        exemplo && h('span.selo.selo-exemplo', null, 'Exemplo'),
        lugar),
      !exemplo && h('div.pn-vaq-acoes', null,
        aberta(c) && !vivo && botao('Atualizar valor', { classe: 'botao-cheio botao-pequeno', onclick: () => atualizarValor(c) }),
        h('a.botao.botao-fantasma.botao-pequeno', { href: `#editar/${c.id}` }, icone('lapis'), h('span', null, 'Editar')),
        h('button.botao.botao-fantasma.botao-pequeno.pn-mais', { type: 'button', 'aria-label': `Mais opções de ${c.titulo}`, onclick: () => maisOpcoes(c, base) }, icone('opcoes'))));
  }

  // Depois de gravar: volta para o começo, onde o quadro acompanha a publicação.
  function depoisDeEnviar(sha, ultima) {
    if (!sha) { V.avisar('Nada mudou.'); return; }
    estado.ultima = { sha, ...ultima };
    if (location.hash === '#inicio' || !location.hash) rotear(); else location.hash = 'inicio';
  }

  const achar = (dados, id) => {
    const c = dados.campanhas.find((x) => x.id === id && !ehExemplo(x));
    if (!c) throw new Falha('conflito', 'Esta vaquinha não existe mais. Ela pode ter sido apagada em outro aparelho.');
    return c;
  };

  // Digita o que está no extrato. Com o PIX automático ligado, serve só para o que chegou de outro jeito.
  function atualizarValor(c) {
    const hoje = diaIso(new Date());
    const vivo = automatica(c), [soma1, vezes1] = somado(c);
    let somar = true;
    const valor = campo('', { dinheiro: true, placeholder: '0,00' });
    const doacoes = campo('', { inputmode: 'numeric', placeholder: '0', max: 7 });
    const dia = campo('Conferido no extrato em', { type: 'date', valor: hoje, max: null });
    dia.entrada.max = hoje;
    const resultado = h('p.pn-resultado', { 'aria-live': 'polite' });
    const conta1 = Number(c.arrecadado) || 0, conta2 = Number(c.doacoes) || 0;
    const quantas = () => parseInt(doacoes.entrada.value.replace(/\D/g, ''), 10) || 0;
    const novo = () => (somar ? [centavos(conta1 + valor.numero), conta2 + quantas()] : [valor.numero, quantas()]);
    const noSite = (total, n) => [h('strong', null, reais(centavos(total + soma1 / 100))), ` em ${plural(n + vezes1, 'doação', 'doações')}${soma1 ? ', contando o PIX automático' : ''}.`];
    function atualizar() {
      valor.el.querySelector('label span').textContent = somar ? 'Quanto entrou' : soma1 || vivo ? 'Total somado à mão até agora' : 'Total arrecadado até agora';
      doacoes.el.querySelector('label span').textContent = somar ? 'Quantas doações entraram' : soma1 || vivo ? 'Quantas doações à mão' : 'Total de doações até agora';
      const [total, n] = novo();
      const digitou = limpo(valor.entrada.value) || limpo(doacoes.entrada.value);
      trocar(resultado, digitou ? [icone('seguir'), h('span', null, 'O site vai mostrar ', noSite(total, n),
        total < conta1 && ' É menos do que está no site agora: confira antes.')] : [icone('info'), h('span', null, 'Agora o site mostra ', noSite(conta1, conta2))]);
    }
    const modo = (texto, vale) => h('label.pn-aba', null, h('input', { type: 'radio', name: 'pn-modo', checked: somar === vale, onchange: () => {
      somar = vale;
      valor.valor = vale ? '' : numero(conta1);
      doacoes.valor = vale ? '' : String(conta2);
      valor.errar('');
      atualizar();
    } }), h('span', null, texto));
    [valor, doacoes].forEach((x) => x.entrada.addEventListener('input', atualizar));
    atualizar();

    janela(vivo ? 'Somar doação à mão' : 'Atualizar valor', (fechar) => h('form', { novalidate: true, onsubmit: async (ev) => {
      ev.preventDefault();
      if (!limpo(valor.entrada.value)) { valor.errar('Digite o valor que está no extrato.'); valor.entrada.focus(); return; }
      if (somar && !valor.numero) { valor.errar('O valor precisa ser maior que zero.'); valor.entrada.focus(); return; }
      if (!/^\d{4}-\d\d-\d\d$/.test(dia.entrada.value) || dia.entrada.value > hoje) { dia.errar('Escolha o dia em que você olhou o extrato.'); return; }
      const eraSoma = somar, soma = valor.numero, mais = quantas(), conferido = dia.entrada.value;
      await comBotao(ev.target.querySelector('.botao'), async (andamento) => {
        const sha = await enviar({ mensagem: `Valor atualizado: ${c.titulo}`, andamento, aplicar: (dados) => {
          const atual = achar(dados, c.id);
          atual.arrecadado = eraSoma ? centavos((Number(atual.arrecadado) || 0) + soma) : soma;
          atual.doacoes = eraSoma ? (Number(atual.doacoes) || 0) + mais : mais;
          atual.atualizado_em = conferido;
        } });
        fechar();
        depoisDeEnviar(sha, { id: c.id, titulo: c.titulo, texto: 'Valor atualizado' });
      });
    } },
    h('p.dialogo-campanha', null, c.titulo),
    h('div.pn-abas', { role: 'radiogroup', 'aria-label': 'Como você quer digitar' }, modo('Somar novas', true), modo('Digitar o total', false)),
    h('div.pn-par', null, valor.el, doacoes.el), dia.el, resultado,
    h('p.dica', null, vivo ? 'Só o que chegou de outro jeito, como pela chave PIX de reserva. O PIX automático já soma sozinho.'
      : 'Use sempre o que está no extrato da conta: é esse valor que as pessoas vão ver.'),
    h('div.pn-botoes', null, botao('Publicar o valor', { type: 'submit', classe: 'botao-cheio botao-grande' }))));
  }

  async function maisOpcoes(c, base) {
    const primeira = base.dados.campanhas.filter((x) => aberta(x))[0];
    const opcao = (figura, texto, props) => h(props.href ? 'a.pn-opcao-menu' : 'button.pn-opcao-menu', props.href ? { target: '_blank', rel: 'noopener', ...props } : { type: 'button', ...props }, icone(figura), h('span', null, texto));
    const escolha = await janela(c.titulo, (fechar) => h('div.pn-menu', null,
      opcao('abrir', 'Ver no site', { href: `../c/${c.id}/` }),
      opcao('link', 'Copiar o link', { onclick: () => V.copiar(linkDaVaquinha(c.id), null, 'Link copiado!') }),
      opcao('whatsapp', 'Mandar no WhatsApp', { href: linkDoWhatsapp(c) }),
      aberta(c) && automatica(c) && opcao('mais', 'Somar doação à mão', { onclick: () => fechar('somar') }),
      aberta(c) && c !== primeira && opcao('estrela', 'Colocar em destaque', { onclick: () => fechar('destaque') }),
      aberta(c) ? opcao('check', 'Encerrar a vaquinha', { onclick: () => fechar('encerrar') }) : opcao('coracao', 'Abrir de novo', { onclick: () => fechar('reabrir') }),
      opcao('lixeira', 'Apagar', { class: 'pn-opcao-perigo', onclick: () => fechar('apagar') })));

    const mudar = async (mensagem, texto, aplicar) => {
      mostrar(carregando('Gravando…'));
      try { depoisDeEnviar(await enviar({ mensagem: `${mensagem}: ${c.titulo}`, aplicar }), { id: c.id, titulo: c.titulo, texto }); } catch (erro) { rotear(); mostrarFalha(erro); }
    };
    if (escolha === 'somar') {
      atualizarValor(c);
    } else if (escolha === 'destaque') {
      mudar('Vaquinha em destaque', 'Vaquinha em destaque', (dados) => { const x = achar(dados, c.id); dados.campanhas = [x, ...dados.campanhas.filter((y) => y !== x)]; });
    } else if (escolha === 'encerrar') {
      if (await perguntar('Encerrar a vaquinha?', ['O botão de doar sai da página. Ela continua no ar como **Concluída**, mostrando quanto foi arrecadado.',
        `O valor final vai ficar **${reais(arrecadado(c))}**. ${automatica(c) ? 'Quem já gerou o PIX ainda pode pagar por até 24 horas.' : 'Se ainda falta somar alguma doação, atualize o valor antes.'}`], { sim: 'Encerrar' })) {
        mudar('Vaquinha encerrada', 'Vaquinha encerrada', (dados) => { achar(dados, c.id).status = 'encerrada'; });
      }
    } else if (escolha === 'reabrir') {
      const contas = destinos(c, base.dados.site);
      if (!contas.length) { location.hash = `editar/${c.id}`; V.avisar('Diga como as pessoas vão doar antes de abrir de novo.'); return; }
      if (await perguntar('Abrir de novo?', ['As pessoas vão poder doar outra vez. O dinheiro vai para:', ...contas.map(([onde, quem]) => h('code.pn-chave', null, `${onde} · ${quem}`))], { sim: 'Abrir de novo' })) {
        mudar('Vaquinha aberta de novo', 'Vaquinha aberta de novo', (dados) => { achar(dados, c.id).status = 'aberta'; });
      }
    } else if (escolha === 'apagar') {
      const sim = await janela('Apagar a vaquinha?', (fechar) => [
        h('p', null, frase('A página sai do ar, e quem abrir o link vai ver um aviso de que ela não existe. Quem doou pode estranhar.')),
        aberta(c) && h('p', null, frase('Se a vaquinha só terminou, prefira **encerrar**: a página fica no ar mostrando o resultado.')),
        h('div.pn-botoes', null, aberta(c) && botao('Encerrar em vez de apagar', { classe: 'botao-cheio', onclick: () => fechar('encerrar') }),
          botao('Apagar mesmo assim', { classe: 'pn-perigo', onclick: () => fechar('apagar') }))]);
      if (sim === 'encerrar') mudar('Vaquinha encerrada', 'Vaquinha encerrada', (dados) => { achar(dados, c.id).status = 'encerrada'; });
      if (sim === 'apagar') mudar('Vaquinha apagada', 'Vaquinha apagada', (dados) => { const x = achar(dados, c.id); dados.campanhas = dados.campanhas.filter((y) => y !== x); });
    }
  }


  // ================================================================ quadro da publicação

  function quadroDaPublicacao(base) {
    const quadro = h('section.pn-quadro', { 'aria-live': 'polite', 'aria-label': 'Publicação do site' });
    const minha = estado.ultima && estado.ultima.sha === base.sha ? estado.ultima : null;
    const inicio = minha ? estado.enviadoEm : 0;
    let relogio = 0, parou = false, antes = '', falhas = 0;

    function desenhar(s) {
      const como = JSON.stringify(s);
      if (como === antes) return;
      antes = como;
      quadro.className = 'pn-quadro pn-quadro-' + ({ 'no-ar': minha ? 'certo' : 'calmo', espera: 'espera', presa: 'espera', erro: 'erro', recusada: 'erro', interrompida: 'erro' }[s.fase] || 'andando');
      const nome = minha ? minha.texto : 'Última mudança';
      const passos = (n) => h('ol.pn-andamento', null, ['Mudança enviada', 'GitHub confere e monta o site', 'No ar'].map((t, i) => h('li', { class: i < n ? 'feito' : i === n ? 'agora' : '' }, h('span.pn-ponto', { 'aria-hidden': 'true' }, i < n ? icone('check') : i === n && girando()), t)));
      if (s.fase === 'no-ar') {
        if (!minha) trocar(quadro, icone('check'), h('p', null, `Tudo no ar. Última mudança ${quandoFoi(base.quando)}.`));
        else {
          const viva = base.dados.campanhas.find((c) => c.id === minha.id);
          trocar(quadro, icone('check'), h('div', null, h('h2', null, 'Está no ar!'), h('p', null, `${nome}${minha.titulo ? ': ' + minha.titulo : ''}.`),
            h('div.pn-botoes', null, linkFora('Ver no site', `../${viva ? `c/${viva.id}/` : ''}?v=${base.sha.slice(0, 7)}`, { classe: 'botao-cheio botao-pequeno' }),
              viva && aberta(viva) && linkFora('Mandar no WhatsApp', linkDoWhatsapp(viva), { icone: 'whatsapp', classe: 'botao-fantasma botao-pequeno' }))));
        }
      } else if (s.fase === 'espera') {
        trocar(quadro, icone('escudo'), h('div', null, h('h2', null, 'Falta a sua confirmação'),
          h('p', null, 'Esta mudança só vai ao ar depois que você confirmar na sua conta do GitHub. É a proteção contra golpe: quem pegar a senha do painel não consegue trocar para onde vai o dinheiro.'),
          s.itens.length > 0 && [h('p', null, h('strong', null, 'O que você vai confirmar:')), h('ul.pn-confirmar', null, s.itens.map((t) => h('li', null, t)))],
          h('p', null, frase(`Na página que abrir, toque em **Review deployments**, marque **${AMBIENTE}** e toque em **Approve and deploy**.`)),
          h('div.pn-botoes', null, linkFora('Confirmar no GitHub', s.link, { classe: 'botao-cheio' }), botao('Não fui eu, ou desisti', { onclick: desfazer }))));
      } else if (s.fase === 'presa') {
        trocar(quadro, icone('escudo'), h('div', null, h('h2', null, 'Uma publicação anterior está na frente'),
          h('p', null, 'Ela ficou esperando a sua confirmação e segura esta. Nada se perde: a mudança mais nova já leva as de antes.'),
          h('p', null, frase(`Na página que abrir, toque em **Review deployments**, marque **${AMBIENTE}** e toque em **Reject**.`)),
          h('div.pn-botoes', null, linkFora('Liberar no GitHub', s.link, { classe: 'botao-cheio' }))));
      } else if (s.fase === 'erro') {
        trocar(quadro, icone('alerta'), h('div', null, h('h2', null, 'Não foi publicado'),
          h('p', null, 'O site continua no ar como estava antes. ', s.erros.length ? 'O GitHub encontrou isto:' : 'O GitHub não disse o motivo aqui.'),
          s.erros.length > 0 && h('ul.pn-confirmar', null, s.erros.map((t) => h('li', null, t))),
          h('div.pn-botoes', null, botao('Tentar de novo', { classe: 'botao-cheio', onclick: deNovo }), botao('Desfazer a mudança', { onclick: desfazer }), linkFora('Ver no GitHub', s.link))));
      } else if (s.fase === 'recusada') {
        trocar(quadro, icone('alerta'), h('div', null, h('h2', null, 'Mudança recusada'),
          h('p', null, 'Ela não foi para o ar, mas continua guardada e vai junto na próxima publicação. Desfaça para o painel voltar a ficar igual ao site.'),
          h('div.pn-botoes', null, botao('Desfazer a mudança', { classe: 'botao-cheio', onclick: desfazer }), botao('Pedir a confirmação de novo', { onclick: deNovo }))));
      } else if (s.fase === 'interrompida') {
        trocar(quadro, icone('alerta'), h('div', null, h('h2', null, 'A publicação foi interrompida'), h('p', null, 'O site continua no ar como estava antes.'),
          h('div.pn-botoes', null, botao('Publicar de novo', { classe: 'botao-cheio', onclick: deNovo }))));
      } else if (s.fase === 'sem-notícia') {
        trocar(quadro, icone('info'), h('p', null, `Última mudança ${quandoFoi(base.quando)}.`));
      } else {
        trocar(quadro, h('div', null, h('h2', null, `${nome}: indo para o ar`), passos(1),
          h('p.dica', null, s.demora ? ['Está demorando mais que o normal. ', h('a', { href: s.link, target: '_blank', rel: 'noopener' }, 'Ver no GitHub')] : 'Pode levar alguns minutos. Você já pode fechar o painel: a publicação continua sozinha.')));
      }
    }

    async function deNovo(ev) {
      await comBotao(ev.currentTarget, async (andamento) => {
        const sha = await enviar({ mensagem: 'Publicar de novo', igual: true, andamento });
        depoisDeEnviar(sha, { ...(minha || {}), texto: (minha && minha.texto) || 'Publicação refeita', sha });
      });
    }

    async function desfazer(ev) {
      await comBotao(ev.currentTarget, async (andamento) => {
        andamento('Procurando…');
        const noAr = await versaoNoAr();
        if (!noAr) throw new Falha('dados', 'O site ainda não foi publicado nenhuma vez, então não há para onde voltar.');
        const sim = await perguntar('Desfazer a mudança?', ['O painel volta a ficar igual ao site que está no ar agora.',
          'Se não foi você que fez esta mudança, alguém pode estar com a sua chave: depois de desfazer, abra a Ajuda e veja **Perdi o celular ou desconfio de alguém**.'], { sim: 'Desfazer' });
        if (sim) await restaurar(noAr, 'Mudança desfeita', andamento);
      });
    }

    async function olhar() {
      clearTimeout(relogio);
      let s;
      try {
        s = await situacao(base.sha);
        falhas = 0;
      } catch (erro) {
        if (parou) return;
        if (erro.tipo === 'chave') { mostrarFalha(erro); return; }
        falhas += 1;
        if (falhas < 5) { relogio = setTimeout(olhar, 8000 * falhas); return; }
        s = { fase: 'sem-notícia' };
      }
      if (parou) return;
      const idade = Date.now() - new Date(inicio || base.quando);
      // Sem nenhuma rodada para uma mudança antiga: o GitHub já apagou o registro dela.
      if (s.fase === 'fila' && !s.itens && idade > 864e5) s = { fase: 'sem-notícia' };
      if (idade > 8 * 60000) s.demora = true;
      desenhar(s);
      if (['fila', 'montando', 'publicando', 'espera', 'presa'].includes(s.fase)) relogio = setTimeout(olhar, document.hidden ? 30000 : s.fase === 'espera' ? 8000 : 5000);
    }
    const aoVoltar = () => { if (!document.hidden && relogio) olhar(); };
    if (minha) desenhar({ fase: 'fila' }); else trocar(quadro, carregando('Vendo se está tudo no ar…'));
    paraLigar.push(() => {
      if (!quadro.isConnected) return;
      document.addEventListener('visibilitychange', aoVoltar);
      limpezas.push(() => { parou = true; clearTimeout(relogio); document.removeEventListener('visibilitychange', aoVoltar); });
      olhar();
    });
    return quadro;
  }


  // ================================================================ foto

  const FOTO_L = 1600, FOTO_A = 900, FOTO_KB = 400;

  // Escolher, arrastar e aproximar. A foto sai daqui refeita, em JPEG, sem os dados escondidos do celular
  // (onde foi tirada, aparelho, data). atual = { url } da foto que já existe, ou { b64 } de um rascunho.
  function editorDeFoto(atual, aoMudar) {
    let imagem = null, zoom = 1, cx = 0.5, cy = 0.4, nova = null, url = (atual && atual.url) || '', fazendo = null;
    const dedos = new Map();
    const quadro = h('canvas.pn-foto-quadro', { width: 1200, height: 675, tabindex: '0', role: 'img', 'aria-label': 'Foto da vaquinha. Use as setas para ajustar.', hidden: true });
    const parada = h('img.pn-foto-quadro', { alt: 'Foto atual', width: 1200, height: 675, hidden: true });
    const arquivo = h('input', { type: 'file', accept: 'image/*', hidden: true, onchange: () => { if (arquivo.files[0]) abrir(arquivo.files[0]); arquivo.value = ''; } });
    const escolher = h('button.pn-foto-escolher', { type: 'button', onclick: () => arquivo.click() }, icone('camera'), h('span', null, h('strong', null, 'Escolher a foto'), h('small', null, 'Deitada fica melhor')));
    const trocarFoto = botao('Trocar a foto', { icone: 'camera', classe: 'botao-fantasma botao-pequeno', onclick: () => arquivo.click() });
    const controle = h('input.pn-zoom', { type: 'range', min: '1', max: '4', step: '0.01', value: '1', 'aria-label': 'Aproximar a foto', oninput: () => { zoom = Number(controle.value); desenhar(); } });
    const ajustes = h('div.pn-foto-ajustes', { hidden: true }, h('p.dica', null, 'Arraste a foto para escolher o que aparece. Aproxime aqui:'), controle);
    const nota = h('p.dica', { hidden: true });
    const erro = h('p.dica.erro', { hidden: true, role: 'alert' });
    const lugar = h('div.pn-foto', null, escolher, parada, quadro);
    const el = h('div.pn-campo', null, lugar, ajustes, h('div.pn-botoes', null, trocarFoto), nota, erro, arquivo);
    const errar = (texto) => { erro.hidden = !texto; erro.textContent = texto || ''; escolher.classList.toggle('pn-foto-falta', !!texto); return !texto; };

    function arrumar() {
      escolher.hidden = !!(imagem || url);
      quadro.hidden = ajustes.hidden = !imagem;
      parada.hidden = !!imagem || !url;
      trocarFoto.hidden = !(imagem || url);
      if (!imagem && url) parada.src = url;
    }

    function recorte() {
      const iw = imagem.naturalWidth, ih = imagem.naturalHeight;
      const escala = Math.max(FOTO_L / iw, FOTO_A / ih) * zoom;
      const w = FOTO_L / escala, a = FOTO_A / escala;
      cx = Math.min(1 - w / iw / 2, Math.max(w / iw / 2, cx));
      cy = Math.min(1 - a / ih / 2, Math.max(a / ih / 2, cy));
      return { x: cx * iw - w / 2, y: cy * ih - a / 2, w, a };
    }

    function pintar(tela2d, L, A) {
      const r = recorte();
      const c = tela2d.getContext('2d');
      c.fillStyle = '#fff';
      c.fillRect(0, 0, L, A);
      c.imageSmoothingQuality = 'high';
      c.drawImage(imagem, r.x, r.y, r.w, r.a, 0, 0, L, A);
      return r;
    }

    const gerarDepois = pausado(450, () => { fazendo = gerar(); });
    function desenhar() { pintar(quadro, quadro.width, quadro.height); nova = null; gerarDepois(); }

    async function gerar() {
      const r = recorte();
      const L = Math.round(Math.min(FOTO_L, Math.max(1200, r.w))), A = Math.round(L * 9 / 16);
      const pronta = document.createElement('canvas');
      pronta.width = L;
      pronta.height = A;
      pintar(pronta, L, A);
      let blob = null;
      for (let q = 0.86; q >= 0.46; q -= 0.08) {
        blob = await new Promise((ok) => pronta.toBlob(ok, 'image/jpeg', q));
        if (blob && blob.size <= FOTO_KB * 1024) break;
      }
      if (!blob) throw new Falha('foto', 'Este navegador não conseguiu preparar a foto.');
      const bytes = new Uint8Array(await blob.arrayBuffer());
      const resumo = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
      if (url && url.startsWith('blob:')) URL.revokeObjectURL(url);
      url = URL.createObjectURL(blob);
      nova = { b64: paraB64(bytes), nome: `capa-${[...resumo.subarray(0, 5)].map((b) => b.toString(16).padStart(2, '0')).join('')}.jpg`, url };
      aoMudar();
      return nova;
    }

    async function abrir(f) {
      errar('');
      const endereco = URL.createObjectURL(f);
      const img = new Image();
      try {
        img.src = endereco;
        await img.decode();
        if (!img.naturalWidth) throw new Error('vazia');
      } catch {
        URL.revokeObjectURL(endereco);
        errar('Não consegui abrir esta foto. Um jeito que funciona: tire um print dela e escolha o print.');
        return;
      }
      imagem = img;
      [zoom, cx, cy] = [1, 0.5, 0.4];
      controle.value = '1';
      const pequena = Math.min(img.naturalWidth, img.naturalHeight * 16 / 9) < 900;
      nota.hidden = !pequena;
      nota.textContent = pequena ? 'Esta foto é pequena e pode ficar borrada. Se tiver uma maior, troque.' : '';
      desenhar();
      arrumar();
    }

    const mover = (dx, dy) => { const r = recorte(); cx -= dx * r.w / imagem.naturalWidth; cy -= dy * r.a / imagem.naturalHeight; desenhar(); };
    quadro.addEventListener('pointerdown', (ev) => { dedos.set(ev.pointerId, [ev.clientX, ev.clientY]); quadro.setPointerCapture(ev.pointerId); });
    quadro.addEventListener('pointermove', (ev) => {
      if (!dedos.has(ev.pointerId)) return;
      const lado = quadro.getBoundingClientRect();
      const antes = [...dedos.values()];
      const [x, y] = dedos.get(ev.pointerId);
      dedos.set(ev.pointerId, [ev.clientX, ev.clientY]);
      if (dedos.size === 2) {
        const depois = [...dedos.values()];
        const vao = (p) => Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]) || 1;
        zoom = Math.min(4, Math.max(1, zoom * vao(depois) / vao(antes)));
        controle.value = String(zoom);
      }
      mover((ev.clientX - x) / lado.width / dedos.size, (ev.clientY - y) / lado.height / dedos.size);
    });
    for (const fim of ['pointerup', 'pointercancel']) quadro.addEventListener(fim, (ev) => dedos.delete(ev.pointerId));
    quadro.addEventListener('keydown', (ev) => {
      const passo = { ArrowLeft: [0.03, 0], ArrowRight: [-0.03, 0], ArrowUp: [0, 0.03], ArrowDown: [0, -0.03] }[ev.key];
      if (passo) { ev.preventDefault(); mover(...passo); }
    });

    if (atual && atual.b64) {
      nova = { b64: atual.b64, nome: atual.nome, url: URL.createObjectURL(new Blob([deB64(atual.b64)], { type: 'image/jpeg' })) };
      url = nova.url;
    }
    arrumar();
    return {
      el, errar, entrada: escolher, abrir,
      get tem() { return !!(imagem || url); },
      get url() { return url; },
      get nova() { return nova; },
      // Espera a foto ficar pronta, se a pessoa acabou de mexer nela.
      async pronta() { if (imagem && !nova) { if (fazendo) await fazendo; if (!nova) await gerar(); } return nova; },
    };
  }


  // ================================================================ formulário da vaquinha

  const lerRascunhos = () => guardado(RASCUNHOS) || {};
  function guardarRascunho(id, dados) {
    const todos = lerRascunhos();
    todos[id] = { ...dados, quando: Date.now() };
    const novos = Object.entries(todos).sort((a, b) => b[1].quando - a[1].quando).slice(0, 4);
    return guardar(RASCUNHOS, Object.fromEntries(novos)) || guardar(RASCUNHOS, { [id]: todos[id] });
  }
  function apagarRascunho(id) {
    const todos = lerRascunhos();
    delete todos[id];
    guardar(RASCUNHOS, Object.keys(todos).length ? todos : null);
  }

  const CAMPOS_DO_FORMULARIO = ['titulo', 'beneficiario', 'resumo', 'categoria', 'capa', 'capa_descricao', 'historia', 'meta', 'uso_do_dinheiro', 'mercadopago', 'pix'];
  const NOMES_DOS_CAMPOS = { titulo: 'Título', beneficiario: 'Para quem é', resumo: 'Resumo', categoria: 'Tipo', capa: 'Foto', capa_descricao: 'Descrição da foto',
    historia: 'História', meta: 'Meta', uso_do_dinheiro: 'Uso do dinheiro', mercadopago: 'PIX automático', pix: 'Chave PIX' };
  const PARTES = { mercadopago: ['ligado', 'relacao'], pix: ['chave', 'titular', 'cidade', 'relacao'] };
  // O campo como texto, para comparar: vazio e ausente são a mesma coisa.
  function comoTexto(k, v) {
    if (PARTES[k]) return JSON.stringify(PARTES[k].map((x) => limpo(v && v[x])));
    return !v || (Array.isArray(v) && !v.length) ? '' : JSON.stringify(v);
  }
  const parteDoFormulario = (c) => CAMPOS_DO_FORMULARIO.map((k) => comoTexto(k, c[k])).join('|');

  async function verFormulario(id) {
    const base = await carregar();
    const original = id ? achar(base.dados, id) : null;
    const nome = id || NOVA;
    const rascunho = lerRascunhos()[nome];
    const v = rascunho ? rascunho.campos : original ? {
      titulo: original.titulo, beneficiario: original.beneficiario, resumo: original.resumo, categoria: original.categoria,
      descricao: original.capa_descricao, historia: (original.historia || []).join('\n\n'), meta: original.meta ? numero(Number(original.meta)) : '',
      itens: (original.uso_do_dinheiro || []).map((i) => [i.item, i.valor ? numero(Number(i.valor)) : '']), pix: { ...original.pix }, mercadopago: { ...original.mercadopago },
    } : {};

    // ---- o básico
    const t = {
      titulo: campo('Título', { valor: v.titulo, max: 70, placeholder: 'Telhado novo para a casa da dona Maria', dica: 'Curto e direto: quem precisa e do quê.' }),
      beneficiario: campo('Quem vai receber a ajuda', { valor: v.beneficiario, max: 60, placeholder: 'Dona Maria e os três netos' }),
      resumo: campo('Resumo', { valor: v.resumo, max: 160, linhas: 2, dica: 'Uma ou duas frases. É o que aparece na lista e quando alguém manda o link.' }),
    };
    const outras = v.categoria && !CATEGORIAS.includes(v.categoria) ? [v.categoria] : [];
    t.categoria = campo('Tipo', { opcoes: ['', ...CATEGORIAS, ...outras], valor: v.categoria || '' });
    const endereco = h('p.pn-endereco', { hidden: !!id });
    const usados = new Set(base.dados.campanhas.filter((c) => !ehExemplo(c)).map((c) => c.id));
    const mostrarEndereco = () => {
      if (id) return;
      const vale = limpo(t.titulo.entrada.value);
      endereco.hidden = !vale;
      trocar(endereco, icone('link'), h('span', null, linkDaVaquinha(idDoTitulo(vale, usados)).replace(/^https?:\/\//, '')));
    };
    t.titulo.entrada.addEventListener('input', mostrarEndereco);
    mostrarEndereco();

    // ---- foto e história
    const fotoAtual = original && !(rascunho && rascunho.foto) ? { url: fotosDaqui.get(semBarra(original.capa)) || '../' + semBarra(original.capa) } : rascunho && rascunho.foto;
    const capa = editorDeFoto(fotoAtual, () => anotar());
    if (fotoAtual && fotoAtual.url && !fotosDaqui.has(semBarra(original.capa))) {
      const img = capa.el.querySelector('img');
      img.addEventListener('error', () => enderecoDaFoto(semBarra(original.capa), base).then((u) => { img.src = u; }, () => {}), { once: true });
    }
    t.descricao = campo('O que aparece na foto', { valor: v.descricao, max: 120, opcional: true, placeholder: 'Casa de tijolo com o telhado quebrado', dica: 'Quem não enxerga ouve este texto no lugar da foto.' });
    t.historia = campo('Conte a história', { valor: v.historia, linhas: 8, paragrafos: true, max: 6000, dica: 'Quem é a pessoa, o que aconteceu e o que muda com a ajuda. Deixe uma linha em branco para começar outro parágrafo.' });

    // ---- meta e uso do dinheiro
    t.meta = campo('Quanto precisa juntar', { valor: v.meta, dinheiro: true, placeholder: '0,00' });
    const itens = [];
    const soma = h('p.pn-soma', { hidden: true });
    const listaDeItens = h('div.pn-itens');
    const somaDosItens = () => centavos(itens.reduce((s, i) => s + i.valor.numero, 0));
    function mostrarSoma() {
      const total = somaDosItens();
      soma.hidden = !total;
      const igual = Math.abs(total - t.meta.numero) < 0.01;
      trocar(soma, h('span', null, 'Soma dos itens: ', h('strong', null, reais(total))),
        igual ? h('span.pn-certo', null, icone('check'), 'igual à meta') : botao('Usar como meta', { classe: 'botao-fantasma botao-pequeno', onclick: () => { t.meta.valor = numero(total); t.meta.errar(''); mostrarSoma(); anotar(); } }));
    }
    function novoItem(texto = '', valor = '', focar = false) {
      const i = { nome: campo('Item', { valor: texto, max: 80, placeholder: 'Telhas e madeira' }), valor: campo('Valor', { valor, dinheiro: true, placeholder: '0,00' }) };
      i.el = h('div.pn-item', null, i.nome.el, i.valor.el, h('button.pn-tirar', { type: 'button', 'aria-label': 'Tirar este item', onclick: () => { itens.splice(itens.indexOf(i), 1); i.el.remove(); mostrarSoma(); anotar(); } }, icone('lixeira')));
      itens.push(i);
      listaDeItens.append(i.el);
      i.valor.entrada.addEventListener('input', mostrarSoma);
      if (focar) i.nome.entrada.focus();
    }
    (v.itens || []).forEach(([a, b]) => novoItem(a, b));
    t.meta.entrada.addEventListener('input', mostrarSoma);
    mostrarSoma();
    if (!id) {
      t.arrecadado = campo('Quanto já juntou', { valor: v.arrecadado, dinheiro: true, opcional: true, placeholder: '0,00' });
      t.doacoes = campo('Em quantas doações', { valor: v.doacoes, opcional: true, inputmode: 'numeric', max: 7, placeholder: '0' });
    }

    // ---- como as pessoas doam
    const doacao = blocoDaDoacao(v, base, original, () => anotar());

    // ---- autorização
    const caixaAutorizou = h('input', { type: 'checkbox', checked: !!v.autorizou || !!id });
    const erroAutorizou = h('p.dica.erro', { hidden: true, role: 'alert' }, 'Marque para continuar.');
    caixaAutorizou.addEventListener('change', () => { erroAutorizou.hidden = true; });

    const formulario = h('form.pn-form', { novalidate: true, onsubmit: (ev) => { ev.preventDefault(); publicar(); } });
    const anotar = pausado(500, () => {
      if (!formulario.isConnected) return;
      const nova = capa.nova;
      guardarRascunho(nome, { foto: nova && { b64: nova.b64, nome: nova.nome }, campos: { titulo: t.titulo.entrada.value, beneficiario: t.beneficiario.entrada.value, resumo: t.resumo.entrada.value,
        categoria: t.categoria.entrada.value, descricao: t.descricao.entrada.value, historia: t.historia.entrada.value, meta: t.meta.entrada.value,
        itens: itens.map((i) => [i.nome.entrada.value, i.valor.entrada.value]), arrecadado: t.arrecadado && t.arrecadado.entrada.value, doacoes: t.doacoes && t.doacoes.entrada.value,
        ...doacao.digitado(), autorizou: caixaAutorizou.checked } });
    });
    formulario.addEventListener('input', anotar);
    formulario.addEventListener('change', anotar);

    // Os dados como vão para o site. Não confere nada: serve também para a prévia.
    function montar() {
      const c = {
        titulo: t.titulo.valor, resumo: t.resumo.valor, categoria: t.categoria.valor,
        capa: original ? original.capa : '', capa_descricao: t.descricao.valor, beneficiario: t.beneficiario.valor,
        meta: t.meta.numero, historia: t.historia.valor.split(/\n\s*\n/).map(limpo).filter(Boolean),
        uso_do_dinheiro: itens.map((i) => ({ item: i.nome.valor, valor: i.valor.numero })).filter((i) => i.item || i.valor), ...doacao.valor(),
      };
      return c;
    }

    function conferir() {
      const c = montar();
      const ruins = [
        !t.titulo.errar(c.titulo ? '' : 'Dê um título para a vaquinha.') && t.titulo,
        !t.beneficiario.errar(c.beneficiario ? '' : 'Diga quem vai receber a ajuda.') && t.beneficiario,
        !t.resumo.errar(c.resumo ? '' : 'Escreva uma ou duas frases.') && t.resumo,
        !t.categoria.errar(c.categoria ? '' : 'Escolha o tipo.') && t.categoria,
        !capa.errar(capa.tem ? '' : 'Escolha uma foto.') && capa,
        !t.historia.errar(c.historia.length ? '' : 'Conte a história: é ela que faz as pessoas ajudarem.') && t.historia,
        !t.meta.errar(c.meta > 0 ? '' : 'Diga quanto precisa juntar.') && t.meta,
        ...itens.map((i) => {
          if (!i.nome.valor && !i.valor.numero) return null;
          if (!i.nome.errar(i.nome.valor ? '' : 'Diga o que é.')) return i.nome;
          return !i.valor.errar(i.valor.numero ? '' : 'Falta o valor.') && i.valor;
        }),
        ...doacao.conferir(),
      ].filter(Boolean);
      if (!caixaAutorizou.checked) { erroAutorizou.hidden = false; ruins.push(caixaAutorizou); }
      if (ruins.length) {
        levarAoErro(ruins);
        V.avisar(ruins.length === 1 ? 'Falta uma coisa. Veja o campo em vermelho.' : `Faltam ${ruins.length} coisas. Veja os campos em vermelho.`);
        return null;
      }
      return c;
    }

    async function publicar() {
      const c = conferir();
      if (!c) return;
      await comBotao(botaoPublicar, async () => {
        const fotoNova = await capa.pronta();
        const novoId = id || idDoTitulo(c.titulo, usados);
        const fotos = [];
        if (fotoNova) {
          c.capa = `img/${novoId}/${fotoNova.nome}`;
          fotos.push({ caminho: c.capa, b64: fotoNova.b64 });
        }
        if (!original && t.arrecadado) {
          c.arrecadado = t.arrecadado.numero;
          c.doacoes = parseInt(t.doacoes.entrada.value.replace(/\D/g, ''), 10) || 0;
        }
        const mudou = original ? CAMPOS_DO_FORMULARIO.filter((k) => comoTexto(k, c[k]) !== comoTexto(k, original[k])) : CAMPOS_DO_FORMULARIO;
        if (original && !mudou.length) { V.avisar('Nada mudou.'); return; }
        const semPerfil = base.dados.site.instagram === PERFIL_DE_EXEMPLO || (!base.dados.site.instagram && base.dados.campanhas.every(ehExemplo));
        const perfil = !original && semPerfil ? campo('Instagram das vaquinhas', { placeholder: '@perfil', autocapitalize: 'off', spellcheck: 'false', dica: 'É onde você mostra as novidades e os comprovantes. Se não tiver, deixe vazio.' }) : null;

        let deixarPassar = false;
        const aplicar = (dados) => {
          const hoje = diaIso(new Date());
          if (original) {
            const atual = achar(dados, id);
            if (!deixarPassar && parteDoFormulario(atual) !== parteDoFormulario(original)) throw new Falha('conflito', 'mudou');
            for (const k of mudou) {
              if (k === 'mercadopago') mudarAutomatico(atual, c[k]);
              else if (c[k] === null) delete atual[k]; else atual[k] = c[k];
            }
          } else {
            const { titulo: tit, resumo, categoria, capa: foto1, capa_descricao, beneficiario, meta, arrecadado, doacoes, historia, uso_do_dinheiro, mercadopago, pix } = c;
            const outrasIds = new Set(dados.campanhas.filter((x) => !ehExemplo(x)).map((x) => x.id));
            if (outrasIds.has(novoId)) throw new Falha('conflito', 'Já existe uma vaquinha com este título. Mude um pouco o título e publique de novo.');
            dados.campanhas = [{ id: novoId, status: 'aberta', titulo: tit, resumo, categoria, capa: foto1, capa_descricao, beneficiario, criada_em: hoje, meta, arrecadado, doacoes,
              atualizado_em: hoje, historia, uso_do_dinheiro, ...(mercadopago && { mercadopago }), ...(pix && { pix }) }, ...dados.campanhas.filter((x) => !ehExemplo(x))];
          }
          if (perfil) {
            dados.site.instagram = lerInstagram(perfil.valor) || '';
            if (!dados.site.instagram && /instagram/i.test(dados.site.slogan || '')) dados.site.slogan = 'Escolha uma vaquinha, doe pelo celular e acompanhe até a meta.';
          }
        };

        const teste = JSON.parse(base.texto);
        aplicar(teste);
        const motivos = vaiPedirConfirmacao(base.dados, teste);
        const juntos = motivos.length > 1 ? `${motivos.slice(0, -1).join(', ')} e ${motivos[motivos.length - 1]}` : motivos[0];
        const trocouConta = mudou.includes('pix') || mudou.includes('mercadopago');
        await janela(original ? 'Publicar as mudanças?' : 'Publicar a vaquinha?', (fechar) => h('form', { novalidate: true, onsubmit: async (ev) => {
          ev.preventDefault();
          if (perfil && !perfil.errar(lerInstagram(perfil.valor) === null ? 'Digite só o nome do perfil, como aparece no Instagram.' : '')) { perfil.entrada.focus(); return; }
          await comBotao(ev.target.querySelector('.botao'), async (andamento) => {
            let sha;
            const pedido = { mensagem: `${original ? 'Vaquinha alterada' : 'Nova vaquinha'}: ${c.titulo}`, aplicar, fotos, andamento };
            try { sha = await enviar(pedido); } catch (erro) {
              if (erro.tipo !== 'conflito' || erro.message !== 'mudou') throw erro;
              if (!await perguntar('Esta vaquinha mudou em outro aparelho', 'Alguém publicou outra versão enquanto você escrevia. Se continuar, vale a sua.', { sim: 'Publicar a minha' })) return;
              deixarPassar = true;
              sha = await enviar(pedido);
            }
            if (fotoNova) fotosDaqui.set(c.capa, fotoNova.url);
            apagarRascunho(nome);
            fechar();
            depoisDeEnviar(sha, { id: novoId, titulo: c.titulo, texto: original ? 'Vaquinha alterada' : 'Vaquinha nova' });
          });
        } },
        h('div.pn-revisao', null, h('img', { src: capa.url, alt: '', width: 1200, height: 675 }), h('div', null, h('strong', null, c.titulo), h('span', null, `Meta de ${reais(c.meta)}`))),
        original && h('p', null, 'O que muda: ', h('strong', null, mudou.map((k) => NOMES_DOS_CAMPOS[k]).join(', ')), '.'),
        (!original || trocouConta) && h('div.pn-destino', null, caixaIcone('escudo'), h('div', null, destinos(c, base.dados.site).map(([onde, quem], i) => h('p', null, i ? 'De reserva, vai para ' : 'O dinheiro vai para ', h('strong', null, quem), h('code.pn-chave', null, onde))))),
        perfil && perfil.el,
        motivos.length > 0 && h('div.pn-nota', null, icone('info'), h('p', null, `O GitHub vai pedir a sua confirmação, porque ${juntos}. O painel mostra o botão daqui a pouco.`)),
        h('div.pn-botoes', null, botao('Publicar', { type: 'submit', classe: 'botao-cheio botao-grande' }), botao('Voltar', { onclick: () => fechar() }))));
      });
    }

    const verPrevia = async () => {
      await capa.pronta();
      janela('Assim vai ficar no site', () => previa({ ...(original || { arrecadado: t.arrecadado.numero, doacoes: parseInt(t.doacoes.entrada.value, 10) || 0 }), ...montar(), mercadopago: original && original.mercadopago }, capa.url), { classe: 'pn-previa' });
    };
    const botaoPublicar = botao(original ? 'Publicar mudanças' : 'Publicar', { type: 'submit', classe: 'botao-cheio' });
    const bloco = (figura, nomeDoBloco, ...conteudo) => h('section.bloco.pn-bloco', null, h('h2', null, caixaIcone(figura), nomeDoBloco), conteudo);

    return por(formulario, [
      voltarPara('inicio', 'Suas vaquinhas'),
      titulo(original ? 'Editar a vaquinha' : 'Nova vaquinha'),
      rascunho && h('div.pn-nota', null, icone('lapis'), h('div', null, h('p', null, `Continuando de onde você parou ${quandoFoi(rascunho.quando)}.`),
        botao('Começar de novo', { classe: 'botao-fantasma botao-pequeno', onclick: async () => {
          if (await perguntar('Começar de novo?', 'O que você escreveu e ainda não publicou se perde.', { sim: 'Começar de novo', perigo: true })) { apagarRascunho(nome); rotear(); }
        } }))),
      bloco('coracao', 'O básico', t.titulo.el, endereco, t.beneficiario.el, t.resumo.el, t.categoria.el),
      bloco('camera', 'A foto', capa.el, t.descricao.el),
      bloco('livro', 'A história', t.historia.el,
        h('div.pn-nota', null, icone('info'), h('p', null, 'Tudo aqui fica público. Não coloque endereço, documento, laudo médico nem o nome completo de crianças.'))),
      bloco('alvo', 'Quanto precisa', t.meta.el, h('p.pn-rotulo', null, 'Para onde vai o dinheiro'),
        h('p.dica', null, 'Quem doa confia mais quando vê a lista.'), listaDeItens, soma,
        h('div.pn-botoes', null, botao('Adicionar um item', { icone: 'mais', classe: 'botao-fantasma botao-pequeno', onclick: () => novoItem('', '', true) })),
        !id && h('div.pn-par.pn-ja-juntou', null, t.arrecadado.el, t.doacoes.el)),
      bloco('cartao', 'Como as pessoas vão doar', doacao.el),
      !id && h('div.pn-autorizou', null, h('label.pn-marcar', null, caixaAutorizou, h('span', null, 'A família (ou o responsável) autorizou publicar a foto e a história.')), erroAutorizou),
      h('div.pn-rodape-form', null, botao('Ver como fica', { icone: 'olho', onclick: verPrevia }), botaoPublicar),
    ]);
  }

  // PIX automático, chave PIX ou os dois, com a chave de reserva. Com o servidor ligado, vaquinha nova começa no automático.
  function blocoDaDoacao(v, base, original, aoMudar) {
    const p = ligacao(base.dados.site);
    const outras = base.dados.campanhas.filter((c) => !ehExemplo(c) && c !== original);
    const modelo = original || outras.find(aberta) || outras[0];
    let usa = { automatico: !!p && (original ? automatica(original) : true), pix: modelo ? !!(modelo.pix && modelo.pix.chave) : !p };
    if (v.usa && v.usa.semServidor && p) usa.pix = usa.pix || !!(v.usa.pix && v.pix && v.pix.chave);     // rascunho de antes de ligar
    else if (v.usa) usa = { automatico: !!(v.usa.automatico && p), pix: !!v.usa.pix };
    const pix = blocoDoPix(v.pix || {}, base, original, aoMudar);
    const automatico = p && blocoDoAutomatico(v.mercadopago || {}, p, outras, aoMudar);
    const erro = h('p.dica.erro', { hidden: true, role: 'alert' }, 'Escolha pelo menos um jeito de doar.');

    const forma = (qual, conteudo) => {
      const nome = h('strong'), texto = h('small'), corpo = h('div.pn-forma-corpo', null, conteudo);
      const caixa = h('input', { type: 'checkbox', checked: usa[qual], disabled: qual === 'automatico' && !p, onchange: () => { usa[qual] = caixa.checked; erro.hidden = true; atualizar(); aoMudar(); } });
      const el = h('div.pn-forma', null, h('label.pn-opcao', null, caixa, h('span', null, nome, texto)), corpo);
      return { el, dizer(titulo, explicacao) { nome.textContent = titulo; texto.textContent = explicacao; corpo.hidden = !usa[qual]; } };
    };
    const formas = { automatico: forma('automatico', automatico && automatico.el), pix: forma('pix', pix.el) };
    function atualizar() {
      formas.automatico.dizer('PIX automático', p ? `O site confirma cada doação e soma sozinho. Cai na conta de ${p.titular}, no Mercado Pago.`
        : 'O site confirma cada doação e soma sozinho. Ainda não está ligado.');
      if (usa.automatico) formas.pix.dizer('Chave PIX de reserva', 'Só aparece se o PIX automático falhar. Estas doações você soma à mão.');
      else formas.pix.dizer('Chave PIX', 'A pessoa copia o código e paga no app do banco. Você olha o extrato e digita o total aqui no painel.');
      pix.reserva(usa.automatico);
    }
    atualizar();
    const el = h('div', null, formas.automatico.el,
      !p && h('p.pn-ligar', null, h('a', { href: '#pix-automatico' }, 'Ligar o PIX automático'), ' (o que você já escreveu fica guardado)'),
      formas.pix.el, erro);
    return {
      el,
      digitado: () => ({ usa: { ...usa, ...(!p && { semServidor: true }) }, pix: pix.digitado(), ...(automatico && { mercadopago: automatico.digitado() }) }),
      valor: () => ({ mercadopago: usa.automatico ? automatico.valor() : null, pix: usa.pix ? pix.valor() : null }),
      conferir() {
        erro.hidden = usa.automatico || usa.pix;
        if (!erro.hidden) return [el.querySelector('input:not([disabled])')];
        return usa.pix ? pix.conferir() : [];
      },
    };
  }

  // Quem recebe é sempre a conta ligada em "PIX automático". Aqui só dá para dizer quem é a pessoa.
  function blocoDoAutomatico(inicial, p, outras, aoMudar) {
    const outra = outras.find(automatica);
    const relacao = campo(`Quem é ${p.titular}`, { valor: inicial.relacao === undefined && outra ? outra.mercadopago.relacao : inicial.relacao, max: 90, opcional: true, placeholder: 'cuida das vaquinhas deste site' });
    const exemploDeFrase = h('p.pn-frase', { 'aria-live': 'polite' });
    const limpa = () => relacao.valor.replace(/\.$/, '').replace(/^que /i, '');
    const atualizar = () => trocar(exemploDeFrase, 'No site: “O dinheiro vai para ', h('strong', null, p.titular), limpa() ? `, que ${limpa()}` : '', '.”');
    relacao.entrada.addEventListener('input', () => { atualizar(); aoMudar(); });
    atualizar();
    return {
      el: h('div', null, relacao.el, exemploDeFrase),
      digitado: () => ({ relacao: relacao.entrada.value }),
      valor: () => ({ ligado: true, ...(limpa() && { relacao: limpa() }) }),
    };
  }

  // Escolher uma chave que já está em uso ou cadastrar outra. Chave nova pede o teste no app do banco.
  function blocoDoPix(inicial, base, original, aoMudar) {
    const chaveDe = (p) => JSON.stringify([p.chave, limpo(p.titular)]);
    const conhecidas = new Map();
    for (const c of [original, ...base.dados.campanhas.filter((x) => aberta(x)), ...base.dados.campanhas]) {
      if (c && !ehExemplo(c) && c.pix && c.pix.chave && !conhecidas.has(chaveDe(c.pix))) conhecidas.set(chaveDe(c.pix), c.pix);
    }
    const lista = [...conhecidas.values()];
    let usar = inicial.chave && conhecidas.has(chaveDe(inicial)) ? conhecidas.get(chaveDe(inicial)) : lista.length && !inicial.chave && !inicial.titular ? lista[0] : null;
    const outra = usar ? {} : inicial;
    const t = {
      chave: campo('Chave PIX', { valor: outra.chave, max: 90, spellcheck: 'false', autocapitalize: 'off', dica: 'CPF, CNPJ, e-mail, telefone com +55 ou chave aleatória.' }),
      titular: campo('Nome do dono da conta', { valor: outra.titular, max: 60, dica: 'Igual ao que aparece no app do banco.' }),
      cidade: campo('Cidade do dono da conta', { valor: outra.cidade, max: 40 }),
    };
    const relacao = campo('Quem é essa pessoa', { valor: inicial.relacao, max: 90, opcional: true, placeholder: 'é a dona da casa' });
    const exemploDeFrase = h('p.pn-frase', { 'aria-live': 'polite' });
    const sobreQuem = h('div', null, relacao.el, exemploDeFrase);
    const conferi = h('input', { type: 'checkbox', checked: !!inicial.conferi });
    const erroConferi = h('p.dica.erro', { hidden: true, role: 'alert' }, 'Faça o teste no app do banco e marque aqui.');
    const nomeTeste = h('strong');
    const qr = h('div.qr', { role: 'img', 'aria-label': 'QR code para testar a chave PIX' });
    let codigo = '';
    const teste = h('div.pn-teste', { hidden: true }, h('h3', null, 'Teste antes de publicar'),
      h('p', null, 'Abra o app do seu banco, pague com PIX copia e cola e veja o nome que aparece. Não precisa terminar o pagamento.'),
      h('div.pn-botoes', null, h('button.botao.botao-fantasma', { type: 'button', onclick: (ev) => V.copiar(codigo, ev.currentTarget, 'Código copiado! Cole no app do banco.') }, icone('copiar'), h('span', null, 'Copiar o código'))),
      h('details', null, h('summary', null, 'Testar com outro celular (QR code)'), qr),
      h('label.pn-marcar', null, conferi, h('span', null, 'Conferi: no app do banco aparece ', nomeTeste, '.')), erroConferi);
    const campos = h('div', null, t.chave.el, h('div.pn-par', null, t.titular.el, t.cidade.el), teste);
    let testado = inicial.conferi ? `${inicial.chave}|${limpo(inicial.titular)}` : '';

    function atualizar() {
      campos.hidden = !!usar;
      const r = conferirChave(t.chave.entrada.value);
      const titular = usar ? usar.titular : t.titular.valor;
      const complemento = relacao.valor.replace(/\.$/, '').replace(/^que /i, '');
      exemploDeFrase.hidden = !titular;
      trocar(exemploDeFrase, 'No site: “O dinheiro vai para ', h('strong', null, titular), complemento ? `, que ${complemento}` : '', '.”');
      const pronta = !usar && !r.erro && t.titular.valor && t.cidade.valor;
      teste.hidden = !pronta;
      if (!pronta) return;
      const agora = `${r.chave}|${t.titular.valor}`;
      if (testado && testado !== agora) conferi.checked = false;   // mudou a chave ou o nome: precisa testar de novo
      testado = agora;
      codigo = V.codigoPix({ chave: r.chave, titular: t.titular.valor, cidade: t.cidade.valor });
      nomeTeste.textContent = t.titular.valor;
      V.desenharQr(qr, codigo);
    }
    function dizerTipo() {
      if (!t.chave.valor) return;
      const r = conferirChave(t.chave.entrada.value);
      if (r.erro) { t.chave.errar(r.erro); return; }
      t.chave.valor = r.chave;
      t.chave.dizer([`Chave do tipo ${r.tipo}.`, ...r.avisos].join(' '));
      atualizar();
    }
    t.chave.entrada.addEventListener('blur', dizerTipo);
    for (const c of [t.chave, t.titular, t.cidade, relacao]) c.entrada.addEventListener('input', atualizar);
    conferi.addEventListener('change', () => { erroConferi.hidden = true; });

    const opcao = (p, texto) => h('label.pn-opcao', null, h('input', { type: 'radio', name: 'pn-pix', checked: usar === p, onchange: () => {
      usar = p;
      if (p) relacao.valor = p.relacao || '';
      atualizar();
      aoMudar();
      if (!p) t.chave.entrada.focus();
    } }), texto);
    if (usar && inicial.relacao === undefined) relacao.valor = usar.relacao || '';
    atualizar();
    if (!usar && inicial.chave) requestAnimationFrame(dizerTipo);

    return {
      el: h('div', null,
        lista.length > 0 && h('div.pn-opcoes', { role: 'radiogroup', 'aria-label': 'Chave PIX' },
          lista.map((p) => opcao(p, h('span', null, h('strong', null, p.titular), h('code', null, p.chave)))),
          opcao(null, h('span', null, h('strong', null, 'Outra chave PIX'), h('small', null, 'Vai pedir um teste no app do banco')))),
        campos, sobreQuem),
      reserva: (sim) => { sobreQuem.hidden = sim; },
      digitado: () => ({ ...(usar || { chave: t.chave.entrada.value, titular: t.titular.entrada.value, cidade: t.cidade.entrada.value }), relacao: relacao.entrada.value, conferi: conferi.checked }),
      valor() {
        const base1 = usar ? { chave: usar.chave, titular: usar.titular, cidade: usar.cidade }
          : { chave: conferirChave(t.chave.entrada.value).chave || '', titular: t.titular.valor, cidade: t.cidade.valor };
        return { ...base1, relacao: relacao.valor.replace(/^que /i, '') };
      },
      conferir() {
        if (usar) return [];
        const r = conferirChave(t.chave.entrada.value);
        const ruins = [
          !t.chave.errar(r.erro || (/@example\.com$/.test(r.chave) ? 'Esta é a chave de exemplo. Coloque a verdadeira.' : '')) && t.chave,
          !t.titular.errar(/[A-Za-z]/.test(semAcento(t.titular.valor)) ? '' : 'Digite o nome que aparece no app do banco.') && t.titular,
          !t.cidade.errar(t.cidade.valor ? '' : 'Digite a cidade.') && t.cidade,
        ].filter(Boolean);
        if (!ruins.length && !conferi.checked) { erroConferi.hidden = false; ruins.push(conferi); }
        return ruins;
      },
    };
  }

  // Desenho aproximado da página, com o mesmo CSS do site.
  function previa(c, urlDaFoto) {
    const p = porcento(c), falta = c.meta - arrecadado(c), quantas = quantasDoacoes(c);
    const total = (c.uso_do_dinheiro || []).reduce((s, i) => s + i.valor, 0) || 1;
    return h('div.campanha', null,
      h('div.cabeca', null, h('div.cabeca-selos', null, h('span.categoria', null, c.categoria || 'Tipo')), h('p.pn-previa-titulo', null, c.titulo || 'Título da vaquinha'),
        h('p.resumo', null, c.resumo || 'Resumo'), h('figure.capa-moldura', null, urlDaFoto && h('img', { src: urlDaFoto, alt: c.capa_descricao || '', width: 1200, height: 675 })),
        c.beneficiario && h('div.faixa-dados', null, h('div.faixa-dado', null, h('span.icone-redondo', null, icone('coracao')), h('div', null, h('span', null, 'Para ajudar'), h('strong', null, c.beneficiario))))),
      h('aside.lateral', null, h('div.painel', null,
        h('p.painel-valor', null, h('strong', null, reais(arrecadado(c))), h('span', null, 'arrecadados')), h('p.painel-meta', null, `de ${reais(c.meta || 0)}`), barra(p, true),
        h('p.painel-linha', null, h('span', null, h('strong', null, textoPorcento(p)), ' da meta'), quantas > 0 && h('span', null, plural(quantas, 'doação', 'doações'))),
        falta > 0 && h('p.painel-falta', null, icone('alvo'), h('span', null, 'Faltam ', h('strong', null, reais(falta)), ' para a meta')),
        h('span.botao.botao-cheio.botao-grande.botao-largo', { 'aria-hidden': 'true' }, icone('coracao'), 'Doar com PIX'))),
      h('div.corpo', null,
        h('section.bloco.historia', null, h('h2', null, caixaIcone('livro'), 'A história'), (c.historia || []).map((x) => h('p', null, x))),
        c.uso_do_dinheiro && c.uso_do_dinheiro.length > 0 && h('section.bloco', null, h('h2', null, caixaIcone('alvo'), 'O que a meta vai pagar'),
          h('ul.gastos', null, c.uso_do_dinheiro.map((i) => h('li', null, h('div.gasto-linha', null, h('span', null, i.item), h('strong', null, reais(i.valor))), h('div.gasto-barra', null, h(`span.w-${Math.min(100, Math.max(1, Math.round(i.valor / total * 100)))}`))))))));
  }


  // ================================================================ PIX automático

  // Liga uma vez só, em três passos: conectar o servidor, pagar um PIX de teste e guardar a conta nos dados do site.
  // Depois disso, cada vaquinha escolhe no formulário se usa.
  const TESTE_DO_PIX = 'painel-teste-do-pix';     // ir ao app do banco pode fechar esta página: na volta, o teste continua

  // Pergunta ao servidor em que pé ele está. Se ele não servir, levanta uma Falha que diz o porquê.
  async function conhecerServidor(endereco) {
    let s;
    try { s = await noServidor(endereco, '/conta'); } catch {
      throw new Falha('sem-resposta', 'Este endereço não respondeu. Veja se ele está igual ao da página do servidor, na Cloudflare.');
    }
    if (s.servidor !== 'pagamentos-das-vaquinhas') throw new Falha('campo', 'Este endereço abriu, mas não é o servidor de pagamentos do site.');
    const site = limpo(s.site).replace(/\/+$/, '');
    if (OFICIAL && site !== OFICIAL.replace(/\/+$/, '')) throw new Falha('campo', `Este servidor só atende o site ${site}.`);
    return s;
  }

  // O que está certo no servidor e o que falta, com o lugar de arrumar.
  function checagem(s) {
    const linhas = [
      [s.banco, s.banco ? 'Banco de dados ligado.' : 'Falta o banco de dados. Na Cloudflare, ele entra em Bindings, com o nome BANCO.'],
      [s.token === 'ok', { ok: 'Chave do Mercado Pago aceita.', falta: 'Falta colar o Access Token do Mercado Pago. Na Cloudflare, é o Secret MP_TOKEN.',
        publica: 'Foi colada a Public Key no lugar do Access Token. Troque o Secret MP_TOKEN pelo Access Token de produção.',
        teste: 'A chave do Mercado Pago é a de teste. Troque o Secret MP_TOKEN pelo Access Token de produção.' }[s.token]
        || 'O Mercado Pago não aceitou a chave. Copie de novo o Access Token de produção para o Secret MP_TOKEN.'],
      [s.aviso === 'ok', { ok: 'Avisos do Mercado Pago chegando.', esperando: 'Nenhum aviso do Mercado Pago chegou ainda.',
        falta: 'Falta a assinatura secreta, o Secret MP_SEGREDO. Sem ela as doações também são confirmadas, só que mais devagar.' }[s.aviso]
        || 'Chegou um aviso com a assinatura errada, e o servidor recusou. Se foi o seu teste, copie de novo a assinatura secreta do Mercado Pago para o Secret MP_SEGREDO.'],
      s.busca === false && [false, 'A última conferência com o Mercado Pago falhou. O servidor tenta de novo sozinho.'],
    ];
    return h('ul.pn-checagem', null, linhas.filter(Boolean).map(([certo, texto]) => h('li', { class: certo && 'certo' }, icone(certo ? 'check' : 'alerta'), h('span', null, texto))));
  }

  // O que está diferente do que foi conferido no teste de R$ 1,00. Vazio quando está tudo certo.
  function desviosDoPix(p, s) {
    const outraChave = s.chave && travados(p).length > 0 && !travados(p).includes(s.chave);
    return [
      s.conta && s.conta !== p.conta && h('div.pn-nota', null, icone('alerta'), h('p', null, h('strong', null, 'O servidor está recebendo em outra conta do Mercado Pago'),
        `, a nº ${s.conta}${s.nome ? `, de ${s.nome}` : ''}. Se foi você que trocou, ligue de novo. Se não foi, troque já as senhas do Mercado Pago e da Cloudflare.`)),
      outraChave && h('div.pn-nota', null, icone('alerta'), h('div', null,
        h('p', null, h('strong', null, 'O PIX automático está indo para outra chave PIX.'), ' Por segurança, o site parou de mostrar o código. Se você mudou as chaves PIX da conta do Mercado Pago, é só refazer o teste. '
          + 'Se não mudou, alguém pode ter entrado no servidor: troque já as senhas do GitHub, da Cloudflare e do Mercado Pago.'),
        h('a.botao.botao-fantasma.botao-pequeno', { href: '#pix-automatico/trocar' }, h('span', null, 'Refazer o teste')))),
    ].filter(Boolean);
  }

  async function verPixAutomatico(parte) {
    const base = await carregar();
    const p = ligacao(base.dados.site);
    const pronta = p && parte !== 'trocar';
    return h('div.pn-form', null, pronta || !p ? voltarPara('inicio', 'Suas vaquinhas') : voltarPara('pix-automatico'), titulo('PIX automático'),
      h('p.resumo', null, 'A pessoa paga no app do banco dela, o site confirma na hora e o total da vaquinha sobe sozinho.'),
      pronta ? ligacaoPronta(p, base) : ligarServidor(p, base));
  }

  function ligacaoPronta(p, base) {
    const endereco = lerServidor(p.servidor);
    const lugar = h('div', { role: 'status' });
    async function olhar() {
      trocar(lugar, carregando('Perguntando ao servidor…'));
      const pagina = (rotulo) => linkFora(rotulo, endereco, { classe: 'botao-fantasma botao-pequeno' });
      try {
        const s = await conhecerServidor(endereco);
        trocar(lugar, desviosDoPix(p, s), checagem(s), h('div.pn-botoes', null, pagina('Abrir a página do servidor')));
      } catch (erro) {
        if (!erro.tipo) throw erro;
        trocar(lugar, h('p.dica.erro', null, erro.tipo === 'sem-resposta' ? 'O servidor não respondeu agora. Enquanto ele não volta, só recebem as vaquinhas com chave PIX de reserva.' : erro.message),
          h('div.pn-botoes', null, botao('Perguntar de novo', { classe: 'botao-fantasma botao-pequeno', onclick: olhar }), pagina('Abrir o servidor')));
      }
    }
    paraLigar.push(olhar);
    const abertas = base.dados.campanhas.filter((c) => aberta(c) && !ehExemplo(c)), sem = abertas.filter((c) => !automatica(c));
    return [
      h('section.bloco.pn-bloco', null, h('h2', null, caixaIcone('qr'), 'Está ligado'),
        h('div.pn-destino', null, caixaIcone('escudo'), h('div', null, h('p', null, 'O dinheiro vai para ', h('strong', null, p.titular), h('code.pn-chave', null, `Mercado Pago, conta nº ${p.conta}`)),
          travados(p).length > 0 && h('p.pn-certo', null, icone('cadeado'), h('span', null, `Destino travado na chave do teste, selo ${travados(p).map(seloCurto).join(' ou ')}.`)))),
        !travados(p).length && h('div.pn-nota', null, icone('alerta'), h('div', null,
          h('p', null, h('strong', null, 'O destino não está travado.'), ' Refaça o teste de R$ 1,00: depois dele, o site só mostra PIX que vá para a sua chave, mesmo que alguém invada o servidor.'),
          h('a.botao.botao-fantasma.botao-pequeno', { href: '#pix-automatico/trocar' }, h('span', null, 'Refazer o teste')))),
        lugar,
        abertas.length > 0 && h('p.pn-quais', null, sem.length ? ['Ainda recebem só pela chave PIX: ', h('strong', null, sem.map((c) => c.titulo).join(', ')), '. Para mudar, toque em Editar na vaquinha.']
          : 'Todas as vaquinhas abertas recebem por aqui.')),
      h('div.pn-botoes', null, h('a.botao.botao-fantasma', { href: '#pix-automatico/trocar' }, h('span', null, 'Refazer o teste ou trocar a conta')))];
  }

  function ligarServidor(antiga, base) {
    const faltaLigar = (dados) => dados.campanhas.filter((c) => aberta(c) && !ehExemplo(c) && !automatica(c) && c.id.length <= 51);
    const guardada = guardado(TESTE_DO_PIX);
    let teste = guardada && typeof guardada.selo === 'string' && Date.now() - guardada.desde < 20 * 3600000 ? guardada : null;
    let servidor = '', conta = {}, relogio = 0, saiu = false;

    const etapa = (n, nome, ...conteudo) => {
      const dentro = h('div', { hidden: n > 1 }, conteudo);
      const li = passo(n, nome, dentro);
      li.classList.toggle('pn-passo-fechado', n > 1);
      return {
        li,
        abrir() { li.classList.remove('pn-passo-fechado'); dentro.hidden = false; },
        concluir(titulo1, texto) {
          li.classList.add('pn-passo-feito');
          trocar(li.querySelector('.pn-passo-corpo'), h('h2', null, titulo1), h('p.pn-certo', null, icone('check'), h('span', null, texto)));
        },
      };
    };

    // ---- 1: o endereço do servidor
    const endereco = campo('Endereço do servidor', { valor: teste ? teste.servidor : antiga ? antiga.servidor : SERVIDOR_MONTADO, inputmode: 'url', autocapitalize: 'off', spellcheck: 'false',
      placeholder: 'https://pagamentos.sua-conta.workers.dev', dica: 'Fica na página do servidor, na Cloudflare, e termina em workers.dev.' });
    const falta = h('div', { role: 'status' });
    const primeira = etapa(1, 'Conecte o servidor',
      h('p', null, frase(antiga ? 'O guia **LIGAR-O-PIX-AUTOMATICO.txt** mostra como criar outro servidor e onde está o endereço dele. Se você não recebeu o guia, peça para quem fez o site.'
        : 'O servidor já está montado, e o endereço dele já está preenchido. Toque em **Conectar** para ver se falta alguma coisa.')),
      h('form', { novalidate: true, onsubmit: conectar }, endereco.el, falta, h('div.pn-botoes', null, botao('Conectar', { type: 'submit', classe: 'botao-cheio' }))));

    async function conectar(ev) {
      if (ev) ev.preventDefault();
      const digitado = lerServidor(endereco.entrada.value);
      trocar(falta);
      if (!endereco.errar(digitado ? '' : 'O endereço termina em workers.dev. Copie da página do servidor, na Cloudflare.')) { endereco.entrada.focus(); return; }
      await comBotao(primeira.li.querySelector('.botao'), async (dizer) => {
        dizer('Conectando…');
        let s;
        try { s = await conhecerServidor(digitado); } catch (erro) {
          if (!erro.tipo) throw erro;
          endereco.errar(erro.message);
          return;
        }
        if (!s.pronto) {
          trocar(falta, h('p', null, 'O servidor respondeu, mas falta terminar de arrumar:'), checagem(s), h('div.pn-botoes', null, linkFora('Abrir a página do servidor', digitado, { classe: 'botao-fantasma botao-pequeno' })));
          return;
        }
        servidor = digitado;
        conta = s;
        primeira.concluir('Servidor conectado', s.nome ? `Mercado Pago de ${s.nome}${s.conta ? `, conta nº ${s.conta}` : ''}.` : 'A chave do Mercado Pago foi aceita.');
        segunda.abrir();
        if (teste && teste.servidor === servidor) mostrarTeste(); else email.entrada.focus();
      });
    }

    // ---- 2: o PIX de teste
    const MOTIVOS = {
      origem: 'O servidor só aceita pedidos feitos no site verdadeiro. Abra o painel pelo endereço que você guardou.',
      configuracao: 'O Mercado Pago não aceitou a chave do servidor. Abra a página do servidor para ver o que falta.',
      muitos: 'Foram muitos pedidos seguidos. Espere um minuto e tente de novo.',
      indisponivel: 'O Mercado Pago não fez o PIX. Veja no app dele se a sua conta tem uma chave PIX cadastrada e tente de novo.',
      'sem-resposta': 'O servidor não respondeu. Tente de novo.',
      venceu: 'Este PIX não vale mais. Faça outro.',
    };
    const email = campo('Seu e-mail', { type: 'email', inputmode: 'email', autocomplete: 'email', autocapitalize: 'none', spellcheck: 'false', dica: 'O Mercado Pago pede um e-mail em cada PIX. O seu não fica guardado.' });
    const semTeste = h('p.dica.erro', { hidden: true, role: 'alert' });
    const formTeste = h('form', { novalidate: true, onsubmit: pedirTeste }, email.el, semTeste, h('div.pn-botoes', null, botao('Fazer o PIX de teste', { type: 'submit', classe: 'botao-cheio' })));
    const qr = h('div.qr', { role: 'img', 'aria-label': 'QR code do PIX de teste' });
    const paraOnde = h('div.pn-para-onde');
    const pagar = h('div', { hidden: true }, paraOnde,
      h('div.pn-botoes', null, h('button.botao.botao-cheio', { type: 'button', onclick: (ev) => V.copiar(teste.codigo, ev.currentTarget, 'Código copiado! Cole no app do banco.') }, icone('copiar'), h('span', null, 'Copiar o código PIX'))),
      h('details', { open: matchMedia('(pointer: fine)').matches }, h('summary', null, 'Pagar com outro celular (QR code)'), qr),
      h('div.esperando', null, h('span.esperando-sinal', { 'aria-hidden': 'true' }), h('p', { role: 'status' }, h('strong', null, 'Esperando o pagamento…'), 'Repare no nome de quem recebe, no app do banco: você vai usar no próximo passo.')),
      h('p', null, h('button.link-botao', { type: 'button', onclick: () => outroTeste() }, 'Fazer outro PIX')));
    const segunda = etapa(2, 'Pague R$ 1,00 de teste',
      h('p', null, 'É um PIX de verdade, para provar que o caminho inteiro funciona. Pague pelo app de outro banco: o dinheiro cai na sua conta do Mercado Pago.'),
      h('div.pn-teste', null, formTeste, pagar));

    async function pedirTeste(ev) {
      ev.preventDefault();
      const meu = lerEmail(email.valor);
      semTeste.hidden = true;
      if (!email.errar(meu ? '' : 'Digite o seu e-mail, como nome@exemplo.com.')) { email.entrada.focus(); return; }
      await comBotao(formTeste.querySelector('.botao'), async (dizer) => {
        dizer('Fazendo o PIX…');
        const fazer = async () => {
          const r = await noServidor(servidor, '/doar', { vaquinha: '_teste', valor: 100, email: meu });
          const campos = V.lerCodigo(r.codigo);
          if (!campos || Math.round(Number(campos['54']) * 100) !== 100) throw new Error('indisponivel');
          return { ...r, selo: await V.seloDoCodigo(r.codigo) };
        };
        try {
          const r = await fazer();
          // O destino só é travado se um segundo PIX, que ninguém paga, for para a mesma chave. Se o Mercado Pago trocasse de
          // chave a cada PIX, a trava pararia as doações.
          const outro = await fazer().catch(() => dormir(2500).then(fazer)).catch(() => null);
          teste = { servidor, chave: r.chave, codigo: r.codigo, desde: Date.now(), selo: outro && outro.selo === r.selo ? r.selo : '' };
        } catch (erro) {
          if (erro.message === 'email') email.errar('O Mercado Pago não aceitou este e-mail. Tente outro.');
          else outroTeste(erro.message);
          return;
        }
        guardar(TESTE_DO_PIX, teste);
        mostrarTeste();
      });
    }

    function mostrarTeste() {
      formTeste.hidden = true;
      pagar.hidden = false;
      mostrarDestino();
      V.desenharQr(qr, teste.codigo);
      acompanhar();
    }

    // Para qual chave PIX o teste vai, e se ela é a de sempre. É a melhor hora de notar um destino trocado.
    function mostrarDestino() {
      const chavePix = V.chaveDoCodigo(teste.codigo), { tipo } = conferirChave(chavePix);
      const antes = antiga ? travados(antiga) : [];
      trocar(paraOnde, chavePix ? [
        h('p', null, `Este PIX vai para a chave PIX${tipo ? ` (${tipo.replace('chave ', '')})` : ''}:`, h('code.pn-chave', null, chavePix)),
        antes.length > 0 && !antes.includes(teste.selo) && h('p.pn-atencao', null, h('strong', null, 'É outra chave, diferente da que está travada hoje.'), ' Só pague se foi você que mudou as chaves PIX da conta.'),
        h('p', null, 'Ela precisa ser sua. As suas chaves aparecem na área PIX do app do Mercado Pago.'),
        ['CPF', 'telefone', 'e-mail'].includes(tipo) && h('p', null, `O seu ${tipo} vai dentro do código que cada pessoa copia. Se preferir não mostrar, deixe só uma chave aleatória na conta do Mercado Pago e faça outro PIX.`),
      ] : h('p', null, 'O código não diz para qual chave PIX vai. Confira bem o nome de quem recebe, no app do banco.'));
    }

    function outroTeste(motivo) {
      clearTimeout(relogio);
      teste = null;
      guardar(TESTE_DO_PIX, null);
      pagar.hidden = true;
      formTeste.hidden = false;
      semTeste.hidden = !motivo;
      semTeste.textContent = motivo ? MOTIVOS[motivo] || MOTIVOS.indisponivel : '';
    }

    async function acompanhar() {
      const este = teste;
      const r = await noServidor(servidor, `/doacao/${este.chave}`).catch((erro) => ({ estado: erro.message }));
      if (saiu || teste !== este) return;
      if (r.estado === 'pago') chegou();
      else if (['vencido', 'devolvido', 'nao_achei'].includes(r.estado)) outroTeste('venceu');
      else relogio = setTimeout(acompanhar, 3000);
    }

    async function chegou() {
      // Depois do primeiro PIX o servidor sabe o número da conta, mesmo que o Mercado Pago não deixe ler o nome dela.
      conta = await conhecerServidor(servidor).catch(() => conta);
      if (saiu) return;
      segunda.concluir('Teste pago', 'O dinheiro entrou, e o site ficou sabendo sozinho.');
      trocar(trava, teste.selo
        ? h('p.pn-certo', null, icone('cadeado'), h('span', null, `Destino travado: o site só vai mostrar PIX que vá para essa chave. Selo ${seloCurto(teste.selo)}.`))
        : h('div.pn-nota', null, icone('alerta'), h('p', null, h('strong', null, 'O destino não pôde ser travado.'), V.chaveDoCodigo(teste.codigo)
          ? ' O Mercado Pago não confirmou a mesma chave em dois PIX seguidos. Pode ligar assim mesmo e refazer o teste outro dia.'
          : ' O código do Mercado Pago não diz para qual chave vai. Pode ligar assim mesmo, mas avise quem fez o site.')),
      h('p', null, h('button.link-botao', { type: 'button', onclick: () => { guardar(TESTE_DO_PIX, null); rotear(); } }, 'Fazer outro teste')));
      titular.valor = limpo(conta.nome).slice(0, 60);
      numeroDaConta.el.hidden = !!conta.conta;
      mostrarFrase();
      terceira.abrir();
      terceira.li.scrollIntoView({ block: 'center', behavior: 'smooth' });
      V.avisar('Chegou! O PIX de teste foi confirmado.');
    }

    // ---- 3: guardar a conta nos dados do site
    const titular = campo('Nome que apareceu no app do banco', { max: 60, dica: 'Escreva igual: quem doa vai conferir este nome antes de pagar.' });
    const numeroDaConta = campo('Número da sua conta no Mercado Pago', { inputmode: 'numeric', max: 20, dica: 'Está no app do Mercado Pago, nos dados da conta.' });
    const exemploDeFrase = h('p.pn-frase', { 'aria-live': 'polite' });
    const mostrarFrase = () => {
      exemploDeFrase.hidden = !titular.valor;
      trocar(exemploDeFrase, 'No site: “O dinheiro vai para ', h('strong', null, titular.valor), '.”');
    };
    titular.entrada.addEventListener('input', mostrarFrase);
    const quantas = faltaLigar(base.dados).length;
    const nasAbertas = h('input', { type: 'checkbox', checked: true });
    const trava = h('div.pn-trava');
    // O servidor diz que o PIX chegou, mas quem prova que ele chegou na conta certa é o app do dono.
    const vi = h('input', { type: 'checkbox', onchange: () => { faltaVer.hidden = true; } });
    const faltaVer = h('p.dica.erro', { hidden: true, role: 'alert' }, 'Abra o app do Mercado Pago e veja se o R$ 1,00 chegou. É isso que prova que a conta é a sua.');
    const terceira = etapa(3, 'Ligue no site', h('form', { novalidate: true, onsubmit: ligar }, trava,
      h('label.pn-marcar.pn-vi', null, vi, h('span', null, 'Abri o app do Mercado Pago e o R$ 1,00 do teste está na minha conta.')), faltaVer,
      titular.el, numeroDaConta.el, exemploDeFrase,
      quantas > 0 && h('label.pn-marcar.pn-nas-abertas', null, nasAbertas, h('span', null, quantas === 1 ? 'Usar também na vaquinha que já está aberta.' : `Usar também nas ${quantas} vaquinhas que já estão abertas.`)),
      h('div.pn-botoes', null, botao('Ligar o PIX automático', { type: 'submit', classe: 'botao-cheio' })),
      h('p.dica', null, 'O GitHub vai pedir a sua confirmação, porque isto diz para onde vai o dinheiro.')));

    async function ligar(ev) {
      ev.preventDefault();
      const nova = { servidor, conta: conta.conta || numeroDaConta.valor.replace(/\D/g, ''), titular: titular.valor };
      const ruins = [
        !titular.errar(/[A-Za-z]/.test(semAcento(nova.titular)) ? '' : 'Digite o nome que o app do banco mostrou.') && titular,
        !numeroDaConta.errar(/^\d{4,20}$/.test(nova.conta) ? '' : 'Digite só os números da conta.') && numeroDaConta,
      ].filter(Boolean);
      if (!vi.checked) { faltaVer.hidden = false; vi.focus(); return; }
      if (ruins.length) { levarAoErro(ruins); return; }
      // Na mesma conta, as chaves já conferidas continuam valendo: ela pode ter mais de uma.
      const mesma = !!antiga && antiga.conta === nova.conta && lerServidor(antiga.servidor) === servidor;
      if (teste.selo) nova.selos_pix = [...new Set([teste.selo, ...(mesma ? travados(antiga) : [])])].slice(0, 5);
      await comBotao(ev.target.querySelector('.botao'), async (andamento) => {
        // Servidor novo com conta nova começa do zero: o que entrou na conta antiga passa a contar como somado à mão.
        const doZero = !!antiga && lerServidor(antiga.servidor) !== servidor && antiga.conta !== nova.conta;
        if (doZero) await buscarTotais(base.dados.site);
        const antigos = estado.totais;
        if (doZero) estado.totais = {};
        const oQue = mesma ? 'Teste do PIX automático refeito' : antiga ? 'Conta do PIX automático trocada' : 'PIX automático ligado';
        const sha = await enviar({ mensagem: oQue, andamento, aplicar: (dados) => {
          for (const c of doZero ? dados.campanhas.filter((x) => x.mercadopago) : []) {
            const [soma, vezes] = somado(c, antigos);
            c.arrecadado = centavos((Number(c.arrecadado) || 0) + soma / 100);
            c.doacoes = (Number(c.doacoes) || 0) + vezes;
            for (const k of ['valor', 'doacoes', 'em']) delete c.mercadopago[k];
          }
          dados.site.pagamentos = nova;
          if (nasAbertas.checked) for (const c of faltaLigar(dados)) mudarAutomatico(c, { ligado: true });
        } });
        guardar(TESTE_DO_PIX, null);
        depoisDeEnviar(sha, { texto: oQue });
        if (!sha) location.hash = 'inicio';
      });
    }

    paraLigar.push(() => {
      limpezas.push(() => { saiu = true; clearTimeout(relogio); });
      if (teste) conectar();
    });
    return [antiga && h('div.pn-nota', null, icone('info'), h('p', null, 'Hoje o dinheiro vai para ', h('strong', null, antiga.titular), `, conta nº ${antiga.conta}. Nada muda até você terminar os três passos.`)),
      h('section.bloco.pn-bloco', null, h('ol.pn-passos', null, primeira.li, segunda.li, terceira.li))];
  }


  // ================================================================ dados do site

  async function verSite() {
    const base = await carregar();
    const s = base.dados.site;
    const t = {
      nome: campo('Nome do site', { valor: s.nome, max: 40 }),
      chamada: campo('Frase grande do começo', { valor: s.chamada, max: 70, linhas: 2, dica: 'O que estiver entre *asteriscos* fica em destaque.' }),
      slogan: campo('Frase de baixo', { valor: s.slogan, max: 160, linhas: 2 }),
      instagram: campo('Instagram', { valor: s.instagram === PERFIL_DE_EXEMPLO ? '' : s.instagram && '@' + s.instagram.replace(/^@/, ''), opcional: true, autocapitalize: 'off', spellcheck: 'false', placeholder: '@perfil', dica: 'Onde ficam as novidades e os comprovantes.' }),
      whatsapp: campo('WhatsApp', { valor: String(s.whatsapp || '').replace(/^55(\d\d)(\d{4,5})(\d{4})$/, '($1) $2-$3'), opcional: true, inputmode: 'tel', placeholder: '(11) 91234-5678', dica: 'Fica público no site.' }),
      facebook: campo('Página do Facebook', { valor: s.facebook, opcional: true, inputmode: 'url', placeholder: 'facebook.com/suapagina' }),
      email: campo('E-mail', { valor: s.email, opcional: true, type: 'email', dica: 'Aparece só na página Privacidade.' }),
      minimo: campo('Doação mínima', { valor: numero(Number(s.doacao_minima) || 20), dinheiro: true }),
      valores: campo('Botões de valor', { valor: (s.valores_sugeridos || []).map((x) => numero(x, x % 1 ? 2 : 0)).join('; '), dica: 'Separe com ponto e vírgula. Ex.: 20; 50; 100' }),
    };
    async function salvar(ev) {
      ev.preventDefault();
      const lidos = { instagram: lerInstagram(t.instagram.valor), whatsapp: lerWhatsapp(t.whatsapp.valor), facebook: lerFacebook(t.facebook.valor), email: lerEmail(t.email.valor) };
      const valores = [...new Set(t.valores.valor.split(/;|,\s|\s+/).map(V.lerValor).filter((x) => x > 0))].sort((a, b) => a - b);
      const ruins = [
        !t.nome.errar(t.nome.valor ? '' : 'O site precisa de um nome.') && t.nome,
        !t.chamada.errar(t.chamada.valor ? '' : 'Escreva a frase do começo do site.') && t.chamada,
        !t.slogan.errar(t.slogan.valor ? '' : 'Escreva uma frase curta.') && t.slogan,
        !t.instagram.errar(lidos.instagram === null ? 'Digite só o nome do perfil, como aparece no Instagram.' : '') && t.instagram,
        !t.whatsapp.errar(lidos.whatsapp === null ? 'Digite o DDD e o número.' : '') && t.whatsapp,
        !t.facebook.errar(lidos.facebook === null ? 'Cole o link da sua página do Facebook.' : '') && t.facebook,
        !t.email.errar(lidos.email === null ? 'Este e-mail não parece certo.' : '') && t.email,
        !t.minimo.errar(t.minimo.numero >= 1 ? '' : 'O mínimo é de R$ 1,00 para cima.') && t.minimo,
        !t.valores.errar(valores.some((x) => x >= t.minimo.numero) ? '' : 'Coloque pelo menos um valor igual ou maior que a doação mínima.') && t.valores,
      ].filter(Boolean);
      if (ruins.length) { levarAoErro(ruins); return; }
      const novos = { nome: t.nome.valor, chamada: t.chamada.valor, slogan: t.slogan.valor, ...lidos, doacao_minima: t.minimo.numero, valores_sugeridos: valores };
      // Sem vaquinha de verdade no ar, o perfil de exemplo pode ficar: o site mostra o lugar dele.
      if (!novos.instagram && s.instagram === PERFIL_DE_EXEMPLO && base.dados.campanhas.every(ehExemplo)) delete novos.instagram;
      await comBotao(ev.target.querySelector('button[type=submit]'), async (andamento) => {
        const sha = await enviar({ mensagem: 'Dados do site alterados', andamento, aplicar: (dados) => {
          for (const k in novos) if (JSON.stringify(dados.site[k] || '') !== JSON.stringify(novos[k] || '')) dados.site[k] = novos[k];
        } });
        depoisDeEnviar(sha, { texto: 'Dados do site' });
      });
    }
    return h('form.pn-form', { novalidate: true, onsubmit: salvar }, voltarPara('inicio', 'Suas vaquinhas'), titulo('Dados do site'),
      h('section.bloco.pn-bloco', null, h('h2', null, caixaIcone('ajustes'), 'Nome e frases'), t.nome.el, t.chamada.el, t.slogan.el),
      h('section.bloco.pn-bloco', null, h('h2', null, caixaIcone('pessoas'), 'Contatos'), t.instagram.el, t.whatsapp.el, t.facebook.el, t.email.el),
      h('section.bloco.pn-bloco', null, h('h2', null, caixaIcone('coracao'), 'Doações'), t.minimo.el, t.valores.el),
      h('div.pn-nota', null, icone('escudo'), h('p', null, 'Mudanças aqui sempre pedem a sua confirmação no GitHub, para ninguém trocar os seus contatos.')),
      h('div.pn-rodape-form', null, botao('Publicar mudanças', { type: 'submit', classe: 'botao-cheio' })));
  }


  // ================================================================ histórico

  // Volta os dados e as fotos para como eram numa versão. As fotos antigas continuam guardadas no GitHub.
  async function restaurar(sha, texto, andamento = () => {}) {
    andamento('Buscando…');
    const antiga = await lerVersao(sha);
    const fotos = [...fotosUsadas(antiga.dados)].filter((f) => FOTO_DE_VAQUINHA.test(f) && antiga.arquivos.has(f)).map((f) => ({ caminho: f, sha: antiga.arquivos.get(f) }));
    const novo = await enviar({ mensagem: `${texto} (versão de ${dataHora(antiga.quando)})`, andamento, fotos,
      aplicar: (dados) => { for (const k of Object.keys(dados)) delete dados[k]; Object.assign(dados, antiga.dados); } });
    depoisDeEnviar(novo, { texto });
  }

  async function verHistorico() {
    const [lista, noAr] = await Promise.all([pedir('GET', noRepo(`/commits?sha=${RAMO}&path=${DADOS}&per_page=40`)), versaoNoAr().catch(() => '')]);
    const linha = (c, i) => h('li.pn-hist', null, h('div', null, h('strong', null, c.commit.message.split('\n')[0]),
      h('small', null, `${quandoFoi(c.commit.committer.date)} · ${c.commit.author.name}`)),
      c.sha === noAr && h('span.selo.pn-selo-ar', null, 'No ar'),
      i > 0 && botao('Voltar para esta', { classe: 'botao-fantasma botao-pequeno', onclick: async (ev) => {
        const b = ev.currentTarget;
        if (await perguntar('Voltar para esta versão?', [`O site inteiro volta a ser como era ${quandoFoi(c.commit.committer.date)}: vaquinhas, fotos, valores e contatos.`,
          'O que mudou depois sai do site, mas continua neste histórico.'], { sim: 'Voltar para esta' })) await comBotao(b, (andamento) => restaurar(c.sha, 'Versão antiga de volta', andamento));
      } }));
    return h('div.pn-form', null, voltarPara('inicio', 'Suas vaquinhas'), titulo('Histórico'), h('p.resumo', null, 'Cada mudança publicada pelo painel. Errou alguma coisa? Volte para uma versão de antes.'),
      h('ol.pn-historico', null, lista.map(linha)));
  }


  // ================================================================ ajuda

  function verAjuda() {
    const pergunta = (nome, ...resposta) => h('details.bloco.pn-pergunta', null, h('summary', null, nome), h('div', null, resposta.map((r) => (typeof r === 'string' ? h('p', null, frase(r)) : r))));
    return h('div.pn-form', null, voltarPara('inicio', 'Suas vaquinhas'), titulo('Ajuda'), h('div.pn-perguntas', null,
      pergunta('Por que às vezes preciso confirmar no GitHub?',
        'Vaquinha nova, foto, chave PIX, conta do PIX automático, contatos e dados do site só vão ao ar depois que você confirma na sua conta do GitHub. Assim, mesmo que alguém descubra a senha do painel, não consegue mandar as doações para outra conta.',
        'Atualizar valor, corrigir texto, encerrar e apagar não pedem confirmação.',
        'Leia a lista antes de confirmar. Se tiver alguma coisa que você não fez, **não confirme**: volte ao painel e toque em **Não fui eu, ou desisti**.'),
      pergunta('Como funciona o PIX automático?',
        'A pessoa escolhe o valor, põe o e-mail e paga no app do banco dela. O dinheiro cai na sua conta do Mercado Pago, e o total da vaquinha sobe sozinho. Se você devolver uma doação, ela sai do total.',
        'Quem faz isso é um servidor pequeno, que fica na sua conta da Cloudflare. Para ver se está tudo certo com ele, abra **PIX automático** no começo do painel.',
        'O Mercado Pago cobra uma tarifa por PIX recebido. O site mostra o valor cheio de cada doação, antes da tarifa.'),
      pergunta('O que impede alguém de desviar as doações?',
        '**O destino travado.** O site só mostra PIX que vá para a chave conferida no teste de R$ 1,00. Mesmo que alguém invada o servidor e troque a conta, o código não aparece para ninguém.',
        '**A sua confirmação.** Trocar a chave, a conta, uma foto ou um contato só vale depois que você confirma no GitHub.',
        '**A vigia.** Quatro vezes por dia, o GitHub confere se o site no ar é igual ao que você publicou e manda um e-mail se achar diferença.',
        'Se você mudar ou apagar a chave PIX da conta do Mercado Pago, refaça o teste em **PIX automático**. Até lá, o site não mostra o PIX automático.'),
      pergunta('E se o PIX automático falhar?',
        'O site oferece a chave PIX de reserva da vaquinha, se você cadastrou uma. O dinheiro vai direto para essa conta, e o site não fica sabendo: olhe o extrato e use **Somar doação à mão**, nos três pontinhos da vaquinha.'),
      pergunta('Publiquei e o site ainda mostra o antigo',
        'Depois que o quadro disser que está no ar, o seu navegador ainda pode mostrar a página antiga por uns 10 minutos. Abra pelo botão **Ver no site**, que busca a nova.'),
      pergunta('Errei. Como volto atrás?', 'Abra o **Histórico** e escolha uma versão de antes. Serve também para trazer de volta uma vaquinha apagada.'),
      pergunta('Perdi o celular ou desconfio de alguém',
        'Faça nesta ordem, em outro aparelho:',
        h('ol.pn-lista', null, h('li', null, 'Entre no GitHub e apague a chave do painel. ', h('a', { href: CHAVES_CRIADAS, target: '_blank', rel: 'noopener' }, 'Abrir a lista de chaves')),
          h('li', null, 'Troque a senha do GitHub e confira se a verificação em duas etapas está ligada.'),
          h('li', null, 'Abra o painel no aparelho novo, faça o primeiro acesso e olhe o Histórico: se tiver mudança que não é sua, volte para a versão de antes.'))),
      pergunta('Quero usar em outro celular ou computador',
        'O site não mostra o painel para ninguém: ele só abre por este endereço. Mande para o outro aparelho e faça o primeiro acesso lá, com outra chave. Cada aparelho tem a sua chave e a sua senha.',
        h('p', null, h('code.pn-chave', null, ENDERECO_DO_PAINEL.replace(/^https?:\/\/|\/$/g, ''))),
        h('div.pn-botoes', null, h('button.botao.botao-fantasma', { type: 'button', onclick: (ev) => V.copiar(ENDERECO_DO_PAINEL, ev.currentTarget, 'Endereço copiado!') }, icone('copiar'), h('span', null, 'Copiar o endereço')))),
      pergunta('Cuidado com golpes',
        'O banco, o Mercado Pago, a Cloudflare, o GitHub e quem fez o site **nunca** pedem a sua chave, a sua senha ou o código de duas etapas. Quem pedir está tentando roubar o site.',
        'Se alguém mandar mensagem pedindo para trocar a chave PIX ou a conta de uma vaquinha, ligue para a pessoa antes. O WhatsApp dela pode ter sido clonado.'),
      pergunta('O que não devo publicar', 'Endereço, documento, laudo médico e nome completo de crianças. O site é público, e o GitHub guarda as versões antigas: mesmo depois de apagado, dá para achar.')),
      h('div.pn-botoes', null, botao('Tirar o painel deste aparelho', { icone: 'lixeira', onclick: async () => {
        if (await perguntar('Tirar o painel deste aparelho?', ['A chave, a senha e os rascunhos guardados aqui são apagados. O site não muda.', 'Depois, apague também a chave no GitHub, se não for mais usar.'], { sim: 'Tirar deste aparelho', perigo: true })) {
          guardar(RASCUNHOS, null);
          esquecerAparelho();
          location.hash = '';
          rotear();
        }
      } })));
  }


  // ================================================================ caminho entre as telas

  const TELAS = { inicio: verInicio, nova: () => verFormulario(null), editar: verFormulario, 'pix-automatico': verPixAutomatico, site: verSite, historico: verHistorico, ajuda: verAjuda };

  async function rotear() {
    const vez = ++vezDaTela;
    document.querySelectorAll('dialog[open]').forEach((d) => d.close());
    if (V.bloqueado) { mostrar(verCopia()); return; }
    if (!REPO) { mostrar(verDesligado()); return; }
    if (!window.crypto || !crypto.subtle) { mostrar(h('section.pn-porta', null, titulo('Abra pelo endereço com https'), h('p', null, 'O navegador só deixa guardar a chave com segurança em endereços que começam com https.'))); return; }
    if (!estado.chave) { mostrar(guardado(COFRE) ? verEntrada() : verPrimeiroAcesso()); return; }
    const [nome, parte] = location.hash.slice(1).split('/');
    const demorou = setTimeout(() => { if (vez === vezDaTela) mostrar(carregando()); }, 150);
    try {
      const conteudo = await (TELAS[nome] || verInicio)(parte);
      clearTimeout(demorou);
      if (vez === vezDaTela && estado.chave) mostrar(conteudo);
    } catch (erro) {
      clearTimeout(demorou);
      if (vez !== vezDaTela) return;
      if (erro.tipo === 'chave') { mostrarFalha(erro); return; }
      if (!erro.tipo) console.error(erro);
      mostrar(h('section.pn-porta', null, caixaIcone('alerta', 'pn-caixa-alerta'), titulo('Não consegui abrir'), h('p', null, erro.message),
        h('div.pn-botoes', null, botao('Tentar de novo', { classe: 'botao-cheio', onclick: rotear }), nome && nome !== 'inicio' && h('a.botao.botao-fantasma', { href: '#inicio' }, h('span', null, 'Ir para o começo')))));
    }
  }

  window.addEventListener('hashchange', () => { if (location.hash !== '#conteudo') rotear(); });

  // Tranca sozinho depois de um tempo sem ninguém mexer.
  const mexeu = () => { estado.toque = Date.now(); };
  for (const ev of ['pointerdown', 'keydown', 'input']) document.addEventListener(ev, mexeu, { passive: true });
  const conferirTempo = () => {
    if (estado.chave && Date.now() - estado.toque > MINUTOS_ABERTO * 60000) trancar('O painel trancou sozinho, por segurança.');
  };
  setInterval(conferirTempo, 20000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) conferirTempo(); });

  // Só as regras, para os testes. Nada aqui dá acesso à chave.
  window.Painel = { conferirChave, lerServidor, idDoTitulo, lerInstagram, lerWhatsapp, lerFacebook, lerEmail, trechosSensiveis, vaiPedirConfirmacao, senhaFraca, fotoDeVaquinha: (x) => FOTO_DE_VAQUINHA.test(x) };

  rotear();
})();
