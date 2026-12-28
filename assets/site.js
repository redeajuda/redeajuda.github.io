/* Site de vaquinhas: PIX copia e cola, QR code, PIX automático, total na hora, janela de doação, copiar e compartilhar.
   A política de segurança das páginas (CSP com Trusted Types) proíbe innerHTML e código
   embutido: aqui todo elemento é criado com criar() e textContent. */
(function () {
  'use strict';

  // ---------- PIX: código "copia e cola" no padrão BR Code do Banco Central ----------
  function campo(id, valor) {
    valor = String(valor);
    return id + String(valor.length).padStart(2, '0') + valor;
  }

  function crc16(texto) {
    var crc = 0xFFFF;
    for (var i = 0; i < texto.length; i++) {
      crc ^= texto.charCodeAt(i) << 8;
      for (var j = 0; j < 8; j++) {
        crc = (crc & 0x8000) ? ((crc << 1) ^ 0x1021) : (crc << 1);
        crc &= 0xFFFF;
      }
    }
    return crc.toString(16).toUpperCase().padStart(4, '0');
  }

  // Nome e cidade vão sem acento e em maiúsculas, como os bancos esperam.
  function limpar(texto, max) {
    return String(texto || '')
      .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
      .replace(/[^A-Za-z0-9 ]/g, '').replace(/\s+/g, ' ').trim()
      .toUpperCase().slice(0, max);
  }

  function codigoPix(o) {
    var conta = campo('00', 'br.gov.bcb.pix') + campo('01', String(o.chave).trim());
    var p = campo('00', '01') + campo('26', conta) + campo('52', '0000') + campo('53', '986');
    if (o.valor) p += campo('54', o.valor.toFixed(2));
    p += campo('58', 'BR') +
      campo('59', limpar(o.titular, 25) || 'DOACAO') +
      campo('60', limpar(o.cidade, 15) || 'BRASIL') +
      campo('62', campo('05', '***')) + '6304';
    return p + crc16(p);
  }

  // Cada letra vira os bytes que ela ocupa. Só faz diferença num texto com acento.
  function emBytes(texto) {
    return Array.prototype.map.call(new TextEncoder().encode(texto), function (b) { return String.fromCharCode(b); }).join('');
  }

  // Separa os campos de um código, ou de um pedaço dele. Devolve null se algum estiver quebrado ou repetido.
  function separar(texto) {
    var campos = {};
    for (var i = 0; i < texto.length;) {
      var id = texto.slice(i, i + 2), tamanho = Number(texto.slice(i + 2, i + 4));
      var valor = texto.slice(i + 4, i + 4 + tamanho);
      if (!/^\d{4}$/.test(texto.slice(i, i + 4)) || valor.length !== tamanho || campos[id] !== undefined) return null;
      campos[id] = valor;
      i += 4 + tamanho;
    }
    return campos;
  }

  // O caminho de volta: os campos de um código. Devolve null se ele não for um PIX inteiro. Num nome com acento, há quem
  // conte letras e há quem conte bytes: valem os dois jeitos.
  function lerCodigo(codigo) {
    codigo = String(codigo || '').trim();
    if (!/^000201.+6304[0-9A-F]{4}$/i.test(codigo)) return null;
    var bytes = emBytes(codigo), fim = codigo.slice(-4).toUpperCase();
    if (crc16(codigo.slice(0, -4)) !== fim && crc16(bytes.slice(0, -4)) !== fim) return null;
    return separar(codigo) || separar(bytes);
  }

  // A chave PIX que recebe o dinheiro, ou '' se não der para ter certeza. Dentro de um código cabem outros destinos, uma
  // cobrança que se repete e até um endereço que o banco consulta na hora: com qualquer um deles, a resposta é ''.
  function chaveDosCampos(campos) {
    var chave = '';
    for (var id in campos) {
      if (id < '02' || (id > '51' && id < '64')) continue;       // versão, valor, nome, cidade: não dizem para onde vai
      var conta = separar(campos[id]);
      if (chave || !conta || String(conta['00']).toLowerCase() !== 'br.gov.bcb.pix' || !conta['01']) return '';
      if (Object.keys(conta).some(function (n) { return n > '02'; })) return '';
      chave = conta['01'].trim().toLowerCase();
    }
    return chave;
  }
  function chaveDoCodigo(codigo) {
    var campos = lerCodigo(codigo);
    var outra = campos && separar(emBytes(String(codigo).trim()));
    var chave = campos ? chaveDosCampos(campos) : '';
    return outra && chaveDosCampos(outra) !== chave ? '' : chave;
  }

  // O selo é a impressão digital da chave PIX: dá para conferir o destino sem escrever a chave no site. A mesma conta está
  // em servidor/pagamentos.js e em ferramentas/monitor.py.
  function seloDoCodigo(codigo) {
    var chave = chaveDoCodigo(codigo);
    if (!chave) return Promise.resolve('');
    return crypto.subtle.digest('SHA-256', new TextEncoder().encode('chave PIX ' + chave)).then(function (resumo) {
      return Array.prototype.map.call(new Uint8Array(resumo), function (b) { return b.toString(16).padStart(2, '0'); }).join('').slice(0, 32);
    });
  }

  window.Vaquinha = { codigoPix: codigoPix, crc16: crc16, lerCodigo: lerCodigo, chaveDoCodigo: chaveDoCodigo, seloDoCodigo: seloDoCodigo };

  // ---------- ajudantes ----------
  function cada(seletor, raiz, fn) {
    Array.prototype.forEach.call((raiz || document).querySelectorAll(seletor), fn);
  }

  function criar(tag, classe, texto) {
    var el = document.createElement(tag);
    if (classe) el.className = classe;
    if (texto) el.textContent = texto;
    return el;
  }

  function reais(v) {
    return v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
  }

  // Aceita "35", "35,50", "1.000", "1.000,00" e "35.5".
  function lerValor(txt) {
    txt = String(txt || '').replace(/[^\d.,]/g, '');
    if (txt.indexOf(',') >= 0) txt = txt.replace(/\./g, '').replace(',', '.');
    else if (/^\d{1,3}(\.\d{3})+$/.test(txt)) txt = txt.replace(/\./g, '');
    var v = parseFloat(txt);
    return isFinite(v) ? Math.round(v * 100) / 100 : 0;
  }

  // Aviso flutuante ("Copiado!"). Dentro da janela de doação ele precisa ficar dentro dela.
  var toast = document.createElement('div');
  toast.className = 'toast';
  toast.setAttribute('role', 'status');
  toast.setAttribute('aria-live', 'polite');
  var timerToast;
  function avisar(msg) {
    var lugar = document.querySelector('dialog[open]') || document.body;
    if (toast.parentNode !== lugar) lugar.appendChild(toast);
    toast.textContent = msg;
    toast.classList.remove('visivel');
    void toast.offsetWidth;
    toast.classList.add('visivel');
    clearTimeout(timerToast);
    // Mensagem comprida fica mais tempo na tela: dá para ler o nome do recebedor.
    timerToast = setTimeout(function () { toast.classList.remove('visivel'); }, Math.max(2800, msg.length * 65));
  }

  // ---------- copiar ----------
  function copiarAntigo(texto) {
    var lugar = document.querySelector('dialog[open]') || document.body;
    var ta = document.createElement('textarea');
    ta.value = texto;
    ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;top:0;left:0;opacity:0;pointer-events:none';
    lugar.appendChild(ta);
    ta.select();
    ta.setSelectionRange(0, texto.length);
    var deu = false;
    try { deu = document.execCommand('copy'); } catch (err) { deu = false; }
    lugar.removeChild(ta);
    return deu;
  }

  function marcarCopiado(botao) {
    var alvo = botao.querySelector('span') || botao;
    if (!botao.hasAttribute('data-rotulo')) botao.setAttribute('data-rotulo', alvo.textContent);
    alvo.textContent = 'Copiado!';
    botao.classList.add('copiado');
    clearTimeout(botao._timer);
    botao._timer = setTimeout(function () {
      alvo.textContent = botao.getAttribute('data-rotulo');
      botao.classList.remove('copiado');
    }, 2200);
  }

  function copiar(texto, botao, msg) {
    function ok() {
      avisar(msg || 'Copiado!');
      if (botao) marcarCopiado(botao);
    }
    function falhou() { avisar('Não deu para copiar. Toque e segure no texto para copiar.'); }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(texto).then(ok, function () {
        if (copiarAntigo(texto)) ok(); else falhou();
      });
    } else if (copiarAntigo(texto)) {
      ok();
    } else {
      falhou();
    }
  }

  document.addEventListener('click', function (ev) {
    var botao = ev.target.closest('[data-copiar]');
    if (!botao) return;
    var alvo = document.querySelector(botao.getAttribute('data-copiar'));
    if (!alvo) return;
    var texto = (alvo.tagName === 'TEXTAREA' || alvo.tagName === 'INPUT') ? alvo.value : alvo.textContent;
    copiar(texto.trim(), botao, botao.getAttribute('data-copiado'));
  });

  // ---------- compartilhar ----------
  var principal = document.querySelector('[data-titulo]');
  var urlPagina = (principal && principal.getAttribute('data-url')) || location.href.split('#')[0];
  var tituloPagina = (principal && principal.getAttribute('data-titulo')) || document.title;
  var convite = (principal && principal.getAttribute('data-convite')) || tituloPagina;

  cada('[data-share]', document, function (el) {
    var tipo = el.getAttribute('data-share');
    if (tipo === 'whatsapp') {
      el.href = 'https://wa.me/?text=' + encodeURIComponent(convite + ' ' + urlPagina);
    } else if (tipo === 'facebook') {
      el.href = 'https://www.facebook.com/sharer/sharer.php?u=' + encodeURIComponent(urlPagina);
    } else if (tipo === 'copiar') {
      el.addEventListener('click', function () { copiar(urlPagina, el, 'Link copiado! Cole onde quiser compartilhar.'); });
    } else if (tipo === 'nativo' && navigator.share) {
      el.hidden = false;
      el.addEventListener('click', function () {
        navigator.share({ title: tituloPagina, text: convite, url: urlPagina }).catch(function () {});
      });
    }
  });

  // ---------- endereço oficial ----------
  // Aberta em outro endereço, ou dentro de outro site (iframe), a página perde a doação e
  // mostra um aviso com o link certo.
  function nomeDoSite(host) {
    return String(host || '').toLowerCase().replace(/^www\./, '').replace(/\.$/, '');
  }
  var etiquetaOficial = document.querySelector('meta[name="endereco-oficial"]');
  var oficial = etiquetaOficial ? etiquetaOficial.getAttribute('content') : '';
  var siteOficial = '';
  try { siteOficial = oficial ? nomeDoSite(new URL(oficial).hostname) : ''; } catch (err) { siteOficial = ''; }
  var noComputador = location.protocol === 'file:' ||
    ['localhost', '127.0.0.1', '[::1]'].indexOf(location.hostname) >= 0;
  var emCopia = !!siteOficial && !noComputador && nomeDoSite(location.hostname) !== siteOficial;
  var emMoldura = !noComputador && window.top !== window.self;
  var bloqueado = emCopia || emMoldura;

  if (bloqueado) {
    cada('#janela-doar, [data-abrir-doacao], [data-barra-fixa], .painel-minimo, noscript', document, function (el) {
      if (el.parentNode) el.parentNode.removeChild(el);
    });
    var alerta = criar('div', 'alerta-copia');
    alerta.setAttribute('role', 'alert');
    var frase = criar('p');
    frase.appendChild(criar('strong', '', emCopia ? 'Esta página é uma cópia.' : 'Esta página está dentro de outro site.'));
    frase.appendChild(document.createTextNode(' Não faça doações por aqui. '));
    var certo = criar('a', '', emCopia ? 'Abrir o site oficial: ' + siteOficial : 'Abrir o site direto');
    certo.href = (principal && principal.getAttribute('data-url')) || oficial || location.href;
    certo.target = '_top';
    certo.rel = 'noopener';
    frase.appendChild(certo);
    alerta.appendChild(frase);
    document.body.insertBefore(alerta, document.body.firstChild);
  }

  // ---------- servidor de pagamentos ----------
  // É ele que faz o PIX automático, confere se foi pago e soma o total (servidor/pagamentos.js). O endereço vem na
  // página, e a política de segurança dela não deixa falar com nenhum outro.
  var etiquetaServidor = bloqueado ? null : document.querySelector('meta[name="servidor-de-pagamentos"]');
  var servidor = etiquetaServidor ? etiquetaServidor.getAttribute('content') : '';
  // As chaves PIX que podem receber por ele, conferidas no teste do painel. Vazio: o destino não está travado.
  var selosPix = etiquetaServidor ? (etiquetaServidor.getAttribute('data-selos-pix') || '').split(' ').filter(Boolean) : [];

  // Devolve os dados. Se o servidor recusar, falha com o código do motivo; se ele não responder, com "sem-resposta".
  function pedirAoServidor(endereco, caminho, dados) {
    var parar = new AbortController();
    var relogio = setTimeout(function () { parar.abort(); }, 30000);
    return fetch(endereco + caminho, {
      method: dados ? 'POST' : 'GET', body: dados ? JSON.stringify(dados) : undefined,
      credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer', signal: parar.signal
    }).then(function (r) { return r.json(); }).catch(function () { return { erro: 'sem-resposta' }; }).then(function (r) {
      clearTimeout(relogio);
      if (!r || r.erro) throw new Error((r && r.erro) || 'sem-resposta');
      return r;
    });
  }

  // ---------- total na hora ----------
  // A página já vem com o total da última publicação. Aqui ele vira o do momento, nos lugares que o gerador marcou
  // (veja ao_vivo, no gerar.py). Os pares são [centavos, doações].
  var totais = {};

  function lerPar(el, nome) { return el.getAttribute(nome).split(' ').map(Number); }

  function mostrarTotais(novos) {
    Object.keys(novos).forEach(function (id) {
      var par = novos[id];
      if (Array.isArray(par) && par.length === 2 && par.every(function (n) { return Number.isSafeInteger(n) && n >= 0; })) totais[id] = par;
    });
    var somados = {};
    cada('[data-total-de]', document, function (el) {
      var id = el.getAttribute('data-total-de');
      somados[id] = totais[id] || lerPar(el, 'data-somado');
      var porFora = lerPar(el, 'data-por-fora');
      mostrarTotal(el, porFora[0] + somados[id][0], porFora[1] + somados[id][1]);
    });
    cada('[data-somar]', document, function (el) {
      var soma = lerPar(el, 'data-por-fora');
      Object.keys(somados).forEach(function (id) { soma[0] += somados[id][0]; soma[1] += somados[id][1]; });
      cada('[data-n="soma"]', el, function (n) {
        n.hidden = !soma[0];
        n.querySelector('dd').textContent = 'R$\u00a0' + Math.floor(soma[0] / 100).toLocaleString('pt-BR');
      });
      cada('[data-n="soma-doacoes"]', el, function (n) {
        n.hidden = !soma[1];
        n.querySelector('dd').textContent = soma[1].toLocaleString('pt-BR');
        n.querySelector('dt').textContent = soma[1] === 1 ? 'doação recebida' : 'doações recebidas';
      });
    });
  }

  function mostrarTotal(el, centavos, doacoes) {
    var meta = Number(el.getAttribute('data-meta'));
    var parte = centavos / meta * 100;
    var parteEscrita = parte.toFixed(1).replace(/\.0$/, '').replace('.', ',') + '%';
    var textos = {
      valor: reais(centavos / 100),
      parte: parteEscrita,
      resumo: 'de ' + reais(meta / 100) + ' · ' + parteEscrita,
      doacoes: doacoes.toLocaleString('pt-BR') + (doacoes === 1 ? ' doação' : ' doações')
    };
    var esconder = { doacoes: !doacoes, falta: centavos >= meta, atingida: centavos < meta, antes: true, agora: false };
    cada('[data-n]', el, function (n) {
      var nome = n.getAttribute('data-n');
      if (nome in textos) n.textContent = textos[nome];
      if (nome in esconder) n.hidden = esconder[nome];
      if (nome === 'falta') n.querySelector('strong').textContent = reais(Math.max(0, meta - centavos) / 100);
    });
    cada('[role="progressbar"]', el, function (barra) {
      var largura = Math.min(100, parte);
      barra.setAttribute('aria-valuenow', largura.toFixed(0));
      barra.firstElementChild.className = 'w-' + (largura > 0 ? Math.max(1, Math.round(largura)) : 0);
    });
  }

  var totaisPedidos = 0;
  function pedirTotais(insistir) {
    totaisPedidos = Date.now();
    pedirAoServidor(servidor, '/totais').then(function (r) {
      mostrarTotais(r.totais || {});
      // Fazia tempo que ninguém visitava o site: o servidor está conferindo agora o que chegou nesse meio-tempo.
      if (r.atrasado && insistir) setTimeout(function () { pedirTotais(false); }, 4000);
    }).catch(function () { /* fica o total da última publicação, com a data dele */ });
  }

  if (servidor && document.querySelector('[data-total-de]')) {
    pedirTotais(true);
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && Date.now() - totaisPedidos > 5 * 60000) pedirTotais(true);
    });
  }

  // ---------- Pixel da Meta: só liga depois que a pessoa aceita (LGPD) ----------
  var etiquetaPixel = bloqueado ? null : document.querySelector('meta[name="pixel-meta"]');
  var idPixel = etiquetaPixel ? etiquetaPixel.getAttribute('content') : '';
  var linkPrivacidade = etiquetaPixel ? etiquetaPixel.getAttribute('data-privacidade') : 'privacidade.html';
  var idCampanha = principal ? principal.getAttribute('data-campanha') : '';
  var CHAVE_ESCOLHA = 'vaquinhas-medicao';

  function escolhaPixel() {
    try { return localStorage.getItem(CHAVE_ESCOLHA); } catch (err) { return null; }
  }
  function guardarEscolha(valor) {
    try {
      if (valor) localStorage.setItem(CHAVE_ESCOLHA, valor); else localStorage.removeItem(CHAVE_ESCOLHA);
    } catch (err) { /* navegador sem armazenamento: pergunta de novo na próxima página */ }
  }

  // Com Trusted Types, o navegador só aceita endereço de script que passar por esta regra.
  // Ela vale também para o código da própria Meta: só carrega script de connect.facebook.net.
  // O console mostra a Meta tentando criar regras próprias ("Creating a TrustedTypePolicy...
  // violates"): é o bloqueio funcionando, e os eventos saem normalmente por esta regra.
  if (idPixel && window.trustedTypes && window.trustedTypes.createPolicy) {
    try {
      window.trustedTypes.createPolicy('default', {
        createScriptURL: function (endereco) {
          var u = new URL(endereco, location.href);
          return u.origin === 'https://connect.facebook.net' ? u.href : null;
        }
      });
    } catch (err) { /* sem a regra, o navegador só não carrega o Pixel */ }
  }

  // Um problema no Pixel nunca pode atrapalhar a doação: por isso o try em volta dele.
  function carregarPixel() {
    try { ligarPixel(); } catch (err) { /* segue sem medir */ }
  }

  function ligarPixel() {
    if (!idPixel || window.fbq) return;
    // Código padrão da Meta, escrito por extenso.
    var fbq = window.fbq = function () {
      if (fbq.callMethod) fbq.callMethod.apply(fbq, arguments); else fbq.queue.push(arguments);
    };
    if (!window._fbq) window._fbq = fbq;
    fbq.push = fbq;
    fbq.loaded = true;
    fbq.version = '2.0';
    fbq.queue = [];
    var script = document.createElement('script');
    script.async = true;
    script.src = 'https://connect.facebook.net/en_US/fbevents.js';
    document.head.appendChild(script);
    fbq('set', 'autoConfig', false, idPixel); // sem eventos automáticos: só os de baixo
    fbq('init', idPixel);
    fbq('track', 'PageView');
    if (idCampanha) fbq('track', 'ViewContent', { content_ids: [idCampanha] });
  }

  function medir(evento, dados) {
    if (!window.fbq || escolhaPixel() !== 'sim') return;
    try { window.fbq('track', evento, dados); } catch (err) { /* segue sem medir */ }
  }

  function perguntarPixel() {
    if (!idPixel || document.querySelector('.consentimento')) return;
    var caixa = criar('div', 'consentimento');
    caixa.setAttribute('role', 'region');
    caixa.setAttribute('aria-label', 'Permissão para medir os anúncios');
    var pergunta = criar('p');
    pergunta.appendChild(criar('strong', '', 'Podemos medir os anúncios?'));
    pergunta.appendChild(document.createTextNode(' Com a sua permissão, o site usa o Pixel da Meta ' +
      'para saber quais anúncios trazem visitas e doações. '));
    var saibaMais = criar('a', '', 'Saiba mais');
    saibaMais.href = linkPrivacidade + '#pixel';
    pergunta.appendChild(saibaMais);
    caixa.appendChild(pergunta);
    var botoes = criar('div', 'consentimento-botoes');
    [['nao', 'botao botao-fantasma botao-pequeno', 'Não, obrigado'],
      ['sim', 'botao botao-cheio botao-pequeno', 'Pode medir']].forEach(function (opcao) {
      var b = criar('button', opcao[1], opcao[2]);
      b.type = 'button';
      b.setAttribute('data-escolha', opcao[0]);
      botoes.appendChild(b);
    });
    caixa.appendChild(botoes);
    caixa.addEventListener('click', function (ev) {
      var botao = ev.target.closest('[data-escolha]');
      if (!botao) return;
      var escolha = botao.getAttribute('data-escolha');
      guardarEscolha(escolha);
      caixa.parentNode.removeChild(caixa);
      if (escolha === 'sim') {
        if (window.fbq) window.fbq('consent', 'grant'); else carregarPixel();
      } else if (window.fbq) {
        window.fbq('consent', 'revoke');
      }
    });
    document.body.appendChild(caixa);
  }

  if (idPixel) {
    var escolhaFeita = escolhaPixel();
    if (escolhaFeita === 'sim') carregarPixel();
    else if (escolhaFeita !== 'nao') perguntarPixel();
  }

  // "Mudar minha escolha" (rodapé e página de privacidade)
  document.addEventListener('click', function (ev) {
    if (!ev.target.closest('[data-rever-pixel]') || !idPixel) return;
    ev.preventDefault();
    guardarEscolha(null);
    perguntarPixel();
  });

  // ---------- QR code ----------
  // Desenha um quadradinho para cada ponto escuro. Devolve false se a biblioteca não carregou.
  function desenharQr(lugar, codigo) {
    lugar.textContent = '';
    if (typeof window.qrcode !== 'function') return false;
    try {
      var q = window.qrcode(0, 'M');
      q.addData(emBytes(codigo));
      q.make();
      var n = q.getModuleCount();
      var desenho = '';
      for (var linha = 0; linha < n; linha++) {
        for (var coluna = 0; coluna < n; coluna++) {
          if (q.isDark(linha, coluna)) desenho += 'M' + coluna + ' ' + linha + 'h1v1h-1z';
        }
      }
      var SVG = 'http://www.w3.org/2000/svg';
      var svg = document.createElementNS(SVG, 'svg');
      svg.setAttribute('viewBox', '0 0 ' + n + ' ' + n);
      svg.setAttribute('shape-rendering', 'crispEdges');
      svg.setAttribute('aria-hidden', 'true');
      svg.setAttribute('focusable', 'false');
      var pontos = document.createElementNS(SVG, 'path');
      pontos.setAttribute('d', desenho);
      pontos.setAttribute('fill', '#000');
      svg.appendChild(pontos);
      lugar.appendChild(svg);
      return true;
    } catch (err) {
      lugar.textContent = '';
      return false;
    }
  }

  // ---------- janela de doação ----------
  var janela = document.getElementById('janela-doar');
  if (janela) iniciarDoacao(janela);

  function iniciarDoacao(d) {
    var minimo = parseFloat(d.getAttribute('data-minimo')) || 20;
    var suportaDialog = typeof d.showModal === 'function';
    var formOutro = d.querySelector('[data-outro-valor]');
    var campoOutro = d.querySelector('#outro-valor');
    var dica = d.querySelector('[data-dica]');
    var dicaPadrao = dica ? dica.textContent : '';
    var caixa = d.querySelector('.dialogo-caixa');
    var automatico = !!servidor && d.hasAttribute('data-automatico');
    var valorAtual = 0;
    var etapaAtual = '';

    function estaAberta() { return d.hasAttribute('open'); }
    function daEtapa(nome) { return d.querySelector('[data-etapa="' + nome + '"]'); }

    function mostrarEtapa(nome) {
      etapaAtual = nome;
      if (nome === 'valor') desistirDoPedido();
      cada('[data-etapa]', d, function (etapa) {
        etapa.hidden = etapa.getAttribute('data-etapa') !== nome;
      });
      if (caixa) caixa.scrollTop = 0;
      if (estaAberta()) daEtapa(nome).querySelector('[data-foco]').focus({ preventScroll: true });
    }

    function limparErro() {
      if (!dica) return;
      dica.textContent = dicaPadrao;
      dica.classList.remove('erro');
      if (campoOutro) campoOutro.removeAttribute('aria-invalid');
    }

    function mostrarErro(msg) {
      dica.textContent = msg;
      dica.classList.add('erro');
      campoOutro.setAttribute('aria-invalid', 'true');
      campoOutro.focus();
    }

    function abrir() {
      limparErro();
      if (campoOutro) campoOutro.value = '';
      mostrarEtapa(doacao ? 'pix-automatico' : 'valor');
      if (suportaDialog) {
        if (!d.open) d.showModal();
      } else {
        d.setAttribute('open', '');
        d.classList.add('sem-suporte');
      }
      document.documentElement.classList.add('travado');
      guardarDoacao();
    }

    function aoFechar() {
      document.documentElement.classList.remove('travado');
      guardarDoacao();
      if (location.hash === '#doar' && window.history && history.replaceState) {
        history.replaceState(null, '', location.pathname + location.search);
      }
    }

    function fechar() {
      if (suportaDialog) {
        d.close();
      } else {
        d.removeAttribute('open');
        aoFechar();
      }
    }

    d.addEventListener('close', aoFechar);

    // Fecha ao tocar fora da janela (só se o toque começou fora dela).
    var comecouFora = false;
    d.addEventListener('pointerdown', function (ev) { comecouFora = ev.target === d; });
    d.addEventListener('click', function (ev) {
      if (ev.target === d && comecouFora) fechar();
    });
    cada('[data-fechar]', d, function (b) { b.addEventListener('click', fechar); });

    document.addEventListener('click', function (ev) {
      var gatilho = ev.target.closest('[data-abrir-doacao]');
      if (!gatilho) return;
      ev.preventDefault();
      abrir();
    });

    function medirPagamento() {
      medir('InitiateCheckout', { value: valorAtual, currency: 'BRL', content_ids: [idCampanha], num_items: 1 });
    }
    function medirDoacao() {
      medir('Donate', { value: valorAtual, currency: 'BRL', content_ids: [idCampanha] });
    }

    function mostrarValor() {
      cada('[data-valor-escolhido]', d, function (el) { el.textContent = reais(valorAtual); });
    }

    function escolher(valor) {
      valorAtual = valor;
      mostrarValor();
      ir(automatico ? 'email' : 'pix');
    }

    function ir(etapa) {
      if (etapa === 'pix') gerarPix();
      if (etapa === 'email') semPix.hidden = true;
      if (etapa === 'obrigado') agradecer('a-conferir');     // "Já fiz o PIX" é o que a pessoa diz, não a confirmação do banco
      else mostrarEtapa(etapa);
    }

    function agradecer(recado) {
      cada('[data-recado]', d, function (el) { el.hidden = el.getAttribute('data-recado') !== recado; });
      medirDoacao();
      mostrarEtapa('obrigado');
    }

    function mostrarCodigo(etapa, codigo) {
      etapa.querySelector('[data-copiaecola]').value = codigo;
      var qr = etapa.querySelector('[data-qr]');
      qr.setAttribute('aria-label', 'QR code do PIX de ' + reais(valorAtual));
      etapa.querySelector('[data-qr-bloco]').hidden = !desenharQr(qr, codigo);
    }

    // PIX comum: o código é montado aqui mesmo, com a chave da vaquinha.
    function gerarPix() {
      mostrarCodigo(daEtapa('pix'), codigoPix({
        chave: d.getAttribute('data-chave'),
        titular: d.getAttribute('data-titular'),
        cidade: d.getAttribute('data-cidade'),
        valor: valorAtual
      }));
      medirPagamento();
    }

    cada('[data-valor]', d, function (botao) {
      botao.addEventListener('click', function () {
        escolher(parseFloat(botao.getAttribute('data-valor')));
      });
    });
    cada('[data-ir]', d, function (botao) {
      botao.addEventListener('click', function () { ir(botao.getAttribute('data-ir')); });
    });

    if (formOutro) {
      formOutro.addEventListener('submit', function (ev) {
        ev.preventDefault();
        var valor = lerValor(campoOutro.value);
        if (!valor) { mostrarErro('Digite o valor que você quer doar.'); return; }
        if (valor < minimo) { mostrarErro('O valor mínimo é ' + reais(minimo) + '.'); return; }
        if (valor > 100000) { mostrarErro('Para valores acima de R$ 100.000,00, fale com a gente antes.'); return; }
        limparErro();
        escolher(valor);
      });
      campoOutro.addEventListener('input', function () {
        var limpo = campoOutro.value.replace(/[^\d.,]/g, '');
        if (limpo !== campoOutro.value) campoOutro.value = limpo;
        if (dica.classList.contains('erro')) limparErro();
      });
    }

    // ---- PIX automático: o servidor faz o código e avisa quando o dinheiro chega
    var doacao = null;                 // o PIX que está esperando o pagamento: { chave, codigo, valor, desde }
    var GUARDADA = 'vaquinhas-doacao-' + idCampanha;
    var semPix = d.querySelector('[data-sem-pix]');
    var LIMITE_DA_ESPERA = 30 * 60000;
    var ESPERANDO = ['Esperando o pagamento…', 'Depois de pagar, volte para esta página: a confirmação aparece sozinha.'];
    var relogio, comecou = 0, falhas = 0, pedido = 0;

    // No celular, a página pode ser recarregada enquanto a pessoa paga no app do banco. Por isso o PIX fica guardado
    // nesta aba, só até ser pago ou a aba fechar.
    function guardarDoacao() {
      if (!automatico) return;
      try {
        if (doacao) sessionStorage.setItem(GUARDADA, JSON.stringify({ doacao: doacao, aberta: estaAberta() }));
        else sessionStorage.removeItem(GUARDADA);
      } catch (err) { /* sem armazenamento: só não continua depois de recarregar */ }
    }

    function guardadaAntes() {
      try {
        var g = JSON.parse(sessionStorage.getItem(GUARDADA));
        if (/^v[a-z2-9]{11}$/.test(g.doacao.chave) && Date.now() - g.doacao.desde < 12 * 3600000) {
          return confere(g.doacao.codigo, g.doacao.valor).then(function () { return g; }, function () { return null; });
        }
      } catch (err) { /* não há nada guardado */ }
      return Promise.resolve(null);
    }

    // O código que chegou é um PIX inteiro, do valor escolhido e para a chave conferida no teste do painel? Sem a última
    // pergunta, quem invadisse o servidor de pagamentos mandaria as doações para outra conta sem ninguém ver.
    function confere(codigo, centavos) {
      var campos = lerCodigo(codigo);
      if (!campos || Math.round(Number(campos['54']) * 100) !== centavos) return Promise.reject(new Error('indisponivel'));
      if (!selosPix.length) return Promise.resolve();
      return seloDoCodigo(codigo).then(function (selo) {
        if (selosPix.indexOf(selo) < 0) throw new Error('destino');
      });
    }

    function mostrarDoacao(nova) {
      doacao = nova;
      valorAtual = doacao.valor / 100;
      mostrarValor();
      mostrarCodigo(daEtapa('pix-automatico'), doacao.codigo);
      situacao(ESPERANDO[0], ESPERANDO[1]);
      comecou = Date.now();
      falhas = 0;
      agendar();
    }

    function situacao(titulo, texto, parou) {
      d.querySelector('[data-esperando]').classList.toggle('parado', !!parou);
      d.querySelector('[data-esperando-titulo]').textContent = titulo;
      d.querySelector('[data-esperando-texto]').textContent = texto;
    }

    // Pergunta de poucos em poucos segundos no começo e mais devagar depois. Com a página escondida (a pessoa está no
    // app do banco), não pergunta; na volta, pergunta na hora.
    function agendar() {
      clearTimeout(relogio);
      var passou = Date.now() - comecou;
      if (!doacao || document.hidden) return;
      if (passou > LIMITE_DA_ESPERA) {
        situacao('Ainda não chegou', 'Já pagou? Toque em “Já paguei” para conferir de novo.', true);
        return;
      }
      relogio = setTimeout(conferir, passou < 60000 ? 3000 : passou < 300000 ? 5000 : 15000);
    }

    function conferir() {
      clearTimeout(relogio);
      var esta = doacao;
      if (!esta) return Promise.resolve('');
      return pedirAoServidor(servidor, '/doacao/' + esta.chave).then(function (r) {
        if (doacao !== esta) return '';
        if (falhas >= 3) situacao(ESPERANDO[0], ESPERANDO[1]);
        falhas = 0;
        if (r.estado === 'pago') confirmada(r);
        else if (r.estado === 'vencido' || r.estado === 'devolvido') encerrada(r.estado);
        else agendar();
        return r.estado;
      }).catch(function () {
        if (doacao !== esta) return '';
        falhas += 1;
        if (falhas === 3) situacao('Sem resposta agora', 'Pode pagar normalmente: a doação entra no total mesmo com esta página fechada.');
        agendar();
        return 'sem-resposta';
      });
    }

    function confirmada(r) {
      doacao = null;
      guardarDoacao();
      valorAtual = r.valor / 100;
      if (r.total) {
        var novos = {};
        novos[idCampanha] = r.total;
        mostrarTotais(novos);
      }
      d.querySelector('[data-valor-confirmado]').textContent = reais(valorAtual);
      agradecer('confirmada');
      if (!estaAberta()) avisar('A sua doação de ' + reais(valorAtual) + ' foi confirmada. Muito obrigado!');
    }

    function encerrada(estado) {
      doacao = null;
      guardarDoacao();
      if (etapaAtual !== 'pix-automatico') return;
      explicar(estado === 'vencido' ? 'Este PIX venceu sem pagamento. Gere outro para doar.' : 'Este pagamento foi devolvido para a sua conta.', false);
      mostrarEtapa('email');
    }

    function explicar(motivo, comReserva) {
      semPix.querySelector('[data-sem-pix-motivo]').textContent = motivo;
      cada('[data-reserva]', semPix, function (el) { el.hidden = !comReserva; });
      semPix.hidden = false;
    }

    var MOTIVOS = {
      valor: 'Este valor não foi aceito. Toque em “Mudar valor” e escolha outro.',
      encerrada: 'Esta vaquinha não está recebendo doações agora. Se ela acabou de abrir, tente de novo em alguns minutos.',
      muitos: 'Muita gente está doando ao mesmo tempo. Espere um minuto e tente de novo.',
      destino: 'Este PIX não passou na conferência de segurança do site, e por isso o código não aparece. Nada saiu da sua conta.',
      'sem-resposta': 'O servidor de pagamentos não respondeu. Confira a sua internet e tente de novo.'
    };

    var formEmail = d.querySelector('[data-gerar-pix]');
    var botaoGerar = formEmail && formEmail.querySelector('[type="submit"]');

    function ocupar(sim) {
      botaoGerar.disabled = sim;
      botaoGerar.querySelector('span').textContent = sim ? 'Gerando o PIX…' : 'Gerar o PIX';
    }

    // A pessoa voltou para escolher outro valor: o PIX que ainda estava sendo feito não serve mais.
    function desistirDoPedido() {
      pedido += 1;
      if (botaoGerar) ocupar(false);
    }

    if (automatico) {
      var campoEmail = formEmail.elements.email;
      var dicaEmail = d.querySelector('[data-dica-email]');
      var dicaEmailPadrao = dicaEmail.textContent;
      var botaoPaguei = d.querySelector('[data-ja-paguei]');

      var acertarEmail = function (erro) {
        dicaEmail.textContent = erro || dicaEmailPadrao;
        dicaEmail.classList.toggle('erro', !!erro);
        if (erro) { campoEmail.setAttribute('aria-invalid', 'true'); campoEmail.focus(); } else campoEmail.removeAttribute('aria-invalid');
      };
      campoEmail.addEventListener('input', function () { if (dicaEmail.classList.contains('erro')) acertarEmail(''); });

      formEmail.addEventListener('submit', function (ev) {
        ev.preventDefault();
        if (botaoGerar.disabled) return;
        var email = campoEmail.value.trim();
        semPix.hidden = true;
        if (!/^[^\s@"'<>(),;:\\[\]]+@[a-z0-9-]+(\.[a-z0-9-]+)+$/i.test(email)) {
          acertarEmail(email ? 'Confira o e-mail: ele precisa ser como nome@exemplo.com.' : 'Digite o seu e-mail.');
          return;
        }
        acertarEmail('');
        ocupar(true);
        var centavos = Math.round(valorAtual * 100);
        var este = ++pedido;
        pedirAoServidor(servidor, '/doar', { vaquinha: idCampanha, valor: centavos, email: email }).then(function (r) {
          return confere(r.codigo, centavos).then(function () { return r; });
        }).then(function (r) {
          if (este !== pedido) return;
          ocupar(false);
          mostrarDoacao({ chave: r.chave, codigo: r.codigo, valor: centavos, desde: Date.now() });
          mostrarEtapa('pix-automatico');
          guardarDoacao();
          medirPagamento();
        }).catch(function (erro) {
          if (este !== pedido) return;
          ocupar(false);
          if (erro.message === 'email') acertarEmail('O Mercado Pago não aceitou este e-mail. Confira ou use outro.');
          else explicar(MOTIVOS[erro.message] || 'Não deu para gerar o PIX agora. Tente de novo daqui a pouco.', erro.message !== 'encerrada' && erro.message !== 'valor');
        });
      });

      botaoPaguei.addEventListener('click', function () {
        botaoPaguei.disabled = true;
        situacao('Conferindo…', 'Perguntando ao Mercado Pago se o pagamento chegou.');
        comecou = Date.now();
        conferir().then(function (estado) {
          botaoPaguei.disabled = false;
          if (estado === 'esperando') situacao('Ainda não chegou', 'O banco pode levar alguns segundos. Se o app já mostrou o comprovante, está tudo certo: a doação entra no total mesmo com esta página fechada.');
          else if (estado === 'sem-resposta') situacao('Sem resposta agora', 'Se o app do banco já mostrou o comprovante, está tudo certo: a doação entra no total mesmo com esta página fechada.');
        });
      });

      var voltou = function () {
        if (document.hidden) { clearTimeout(relogio); return; }
        if (doacao) { comecou = Date.now(); conferir(); }
      };
      document.addEventListener('visibilitychange', voltou);
      window.addEventListener('pageshow', function (ev) { if (ev.persisted) voltou(); });

      guardadaAntes().then(function (antes) {
        if (!antes || doacao) return;
        mostrarDoacao(antes.doacao);
        if (antes.aberta || estaAberta()) abrir();
        conferir();
      });
    }

    if (location.hash === '#doar' && !estaAberta()) abrir();
  }

  // ---------- barra fixa do celular: some quando o botão principal está à vista ----------
  var barraFixa = document.querySelector('[data-barra-fixa]');
  var ctaPrincipal = document.querySelector('[data-cta-principal]');
  if (barraFixa && ctaPrincipal && 'IntersectionObserver' in window) {
    new IntersectionObserver(function (entradas) {
      barraFixa.classList.toggle('escondida', entradas[0].isIntersecting);
    }).observe(ctaPrincipal);
  }

  // ---------- painel lateral: acompanha a rolagem só quando cabe inteiro na tela ----------
  var lateral = document.querySelector('.lateral');
  if (lateral && window.matchMedia) {
    var telaLarga = window.matchMedia('(min-width: 980px)');
    var conferirGruda = function () {
      lateral.classList.toggle('gruda', telaLarga.matches && lateral.offsetHeight + 116 <= window.innerHeight);
    };
    conferirGruda();
    window.addEventListener('resize', conferirGruda);
    if ('ResizeObserver' in window) new ResizeObserver(conferirGruda).observe(lateral);
  }

  // O painel do cliente (painel.js) usa estas mesmas funções, para cada coisa ser feita num lugar só.
  Object.assign(window.Vaquinha, {
    desenharQr: desenharQr, copiar: copiar, avisar: avisar, lerValor: lerValor, reais: reais, bloqueado: bloqueado,
    pedirAoServidor: pedirAoServidor
  });
})();
