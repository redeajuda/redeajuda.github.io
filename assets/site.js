/* Site de vaquinhas: PIX copia e cola, QR code, InfinitePay, janela de doação, copiar e compartilhar.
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

  window.Vaquinha = { codigoPix: codigoPix, crc16: crc16 };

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

  // ---------- volta da InfinitePay ----------
  // Depois de pagar, a pessoa volta para cá com os dados do pagamento no endereço da página. Eles são lidos e tirados
  // dali antes de tudo: não ficam no histórico do navegador, no link de compartilhar nem no Pixel da Meta.
  var volta = null;
  if (/[?&]transaction_nsu=/.test(location.search)) {
    var busca = new URLSearchParams(location.search);
    volta = {};
    ['order_nsu', 'transaction_nsu', 'slug', 'receipt_url', 'capture_method'].forEach(function (nome) {
      volta[nome] = busca.get(nome) || '';
      busca.delete(nome);
    });
    var sobra = busca.toString();
    history.replaceState(null, '', location.pathname + (sobra ? '?' + sobra : '') + location.hash);
  }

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
  // Aberta em outro endereço, ou dentro de outro site (iframe), a página perde a doação e o
  // link da administração, e mostra um aviso com o link certo.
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
    cada('#janela-doar, [data-abrir-doacao], [data-barra-fixa], .painel-minimo, noscript, [data-adm]', document, function (el) {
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

  // ---------- InfinitePay ----------
  // Não tem senha nem chave: basta dizer a conta (InfiniteTag), o valor e o nome da vaquinha, e ela devolve o
  // endereço da página de pagamento.
  var API_DA_INFINITEPAY = 'https://api.checkout.infinitepay.io';

  function pedirInfinitePay(caminho, dados) {
    return new Promise(function (responder) {
      var parar = new AbortController();
      setTimeout(function () { parar.abort(); }, 20000);
      responder(fetch(API_DA_INFINITEPAY + caminho, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(dados),
        credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer', signal: parar.signal
      }).then(function (r) { return r.json(); }));
    });
  }

  // Devolve o endereço só se ele for da própria InfinitePay. Qualquer outro vira ''.
  function daInfinitePay(endereco) {
    try {
      var u = new URL(endereco);
      return u.protocol === 'https:' && !u.username && !u.port && /(^|\.)infinitepay\.(io|com\.br)$/.test(u.hostname) ? u.href : '';
    } catch (err) { return ''; }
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
      q.addData(codigo);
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
    var temPix = d.hasAttribute('data-chave');
    var conta = d.getAttribute('data-infinitepay');
    var recado = d.querySelector('[data-recado]');
    var recadoPadrao = recado.textContent;
    var comprovante = d.querySelector('[data-comprovante]');
    var valorAtual = 0;

    function mostrarEtapa(nome) {
      cada('[data-etapa]', d, function (etapa) {
        etapa.hidden = etapa.getAttribute('data-etapa') !== nome;
      });
      if (caixa) caixa.scrollTop = 0;
      var titulo = d.querySelector('[data-etapa="' + nome + '"] [data-foco]');
      if (titulo && d.open) titulo.focus({ preventScroll: true });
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
      mostrarEtapa('valor');
      if (suportaDialog) {
        if (!d.open) d.showModal();
      } else {
        d.setAttribute('open', '');
        d.classList.add('sem-suporte');
      }
      document.documentElement.classList.add('travado');
    }

    function aoFechar() {
      document.documentElement.classList.remove('travado');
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

    // Com o valor escolhido, vai para o pagamento. Se há duas formas, pergunta antes qual delas.
    function escolher(valor) {
      valorAtual = valor;
      cada('[data-valor-escolhido]', d, function (el) { el.textContent = reais(valor); });
      ir(temPix && conta ? 'forma' : temPix ? 'pix' : 'infinitepay');
    }

    function ir(etapa) {
      if (etapa === 'pix') gerarPix();
      if (etapa === 'infinitepay') erroDoPagamento.hidden = true;
      if (etapa === 'obrigado') {    // "Já fiz o PIX" é o que a pessoa diz, não a confirmação do banco
        recado.textContent = recadoPadrao;
        if (comprovante) comprovante.hidden = true;
        medirDoacao();
      }
      mostrarEtapa(etapa);
    }

    function gerarPix() {
      var codigo = codigoPix({
        chave: d.getAttribute('data-chave'),
        titular: d.getAttribute('data-titular'),
        cidade: d.getAttribute('data-cidade'),
        valor: valorAtual
      });
      d.querySelector('[data-copiaecola]').value = codigo;
      var qr = d.querySelector('[data-qr]');
      var temQr = desenharQr(qr, codigo);
      qr.setAttribute('aria-label', 'QR code do PIX de ' + reais(valorAtual));
      var blocoQr = d.querySelector('[data-qr-bloco]');
      if (blocoQr) blocoQr.hidden = !temQr;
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

    // Cria o pagamento na InfinitePay com o valor escolhido e abre a página dela nesta mesma aba.
    var inicioDoPedido = idCampanha.slice(0, 30) + '-';     // aparece nas vendas da InfinitePay: diz de qual vaquinha é
    var botaoPagar = d.querySelector('[data-pagar]');
    var erroDoPagamento = d.querySelector('[data-erro-do-pagamento]');

    function ocupar(sim) {
      botaoPagar.disabled = sim;
      botaoPagar.querySelector('span').textContent = sim ? 'Abrindo a InfinitePay…' : 'Ir para o pagamento';
    }

    function pagar() {
      erroDoPagamento.hidden = true;
      ocupar(true);
      medirPagamento();
      var sorteio = Array.prototype.map.call(crypto.getRandomValues(new Uint8Array(6)), function (b) { return ('0' + b.toString(16)).slice(-2); });
      var pedido = {
        handle: conta,
        order_nsu: inicioDoPedido + sorteio.join(''),
        items: [{ quantity: 1, price: Math.round(valorAtual * 100), description: ('Doação: ' + tituloPagina).slice(0, 100) }]
      };
      if (location.protocol === 'https:') pedido.redirect_url = location.origin + location.pathname;
      pedirInfinitePay('/links', pedido).then(function (r) {
        var destino = daInfinitePay(r && r.url);
        if (!destino) throw new Error('a InfinitePay não devolveu a página de pagamento');
        location.assign(destino);
        // No celular pode abrir o app da InfinitePay, e esta página continua aqui: o botão volta a funcionar.
        setTimeout(function () { ocupar(false); }, 4000);
      }).catch(function () {
        ocupar(false);
        erroDoPagamento.textContent = 'A página da InfinitePay não abriu. Tente de novo' + (temPix ? ' ou doe por PIX.' : ' daqui a pouco.');
        erroDoPagamento.hidden = false;
      });
    }
    if (botaoPagar) botaoPagar.addEventListener('click', pagar);

    // Quem volta só vê o agradecimento se a própria InfinitePay disser que o pagamento foi feito.
    function conferirVolta(tentativas) {
      return pedirInfinitePay('/payment_check', {
        handle: conta, order_nsu: volta.order_nsu, transaction_nsu: volta.transaction_nsu, slug: volta.slug
      }).then(function (r) {
        if (r && r.success === true && r.paid === true && r.amount > 0) return r.amount / 100;
        if (tentativas < 2) throw new Error('a InfinitePay não confirmou');
        return new Promise(function (ok) { setTimeout(ok, 2500); }).then(function () { return conferirVolta(tentativas - 1); });
      });
    }

    if (volta && conta && volta.order_nsu.indexOf(inicioDoPedido) === 0) {
      abrir();
      mostrarEtapa('volta');
      conferirVolta(3).then(function (valor) {
        valorAtual = valor;
        medirDoacao();
        var confirmada = 'A InfinitePay confirmou a sua doação de ' + reais(valor) + '.';
        if (!d.open) { avisar(confirmada + ' Muito obrigado!'); return; }
        recado.textContent = confirmada + ' Ela';
        var link = daInfinitePay(volta.receipt_url);
        if (link) comprovante.querySelector('a').href = link;
        comprovante.hidden = !link;
        mostrarEtapa('obrigado');
      }).catch(function () {
        d.querySelector('[data-volta-titulo]').textContent = 'Ainda sem confirmação';
        d.querySelector('[data-volta-texto]').textContent = 'A InfinitePay ainda não confirmou o pagamento. Se ele saiu da ' +
          'sua conta, está tudo certo: a doação entra no total depois da conferência no extrato.';
      });
    } else if (location.hash === '#doar') {
      abrir();
    }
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
    pedirInfinitePay: pedirInfinitePay, daInfinitePay: daInfinitePay
  });
})();
