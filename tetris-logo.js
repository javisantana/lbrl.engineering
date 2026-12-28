(function () {
  "use strict";

  var GRID_W = 31;
  var GRID_H = 10;

  // Snappy sequential Game Boy speed-Tetris timings (~3.9s build, ~4.7s total)
  var ENTER_DUR = 0.01;
  var ROT_DUR = 0.013;
  var SLIDE_DUR = 0.009;
  var DROP_STEP_BASE = 0.0028;
  var HOLD_BEFORE_FUSE = 0.38;
  var FUSE_DUR = 0.42;
  var LOCK_FLASH_DUR = 0.09;
  var FIRST_IDLE_MIN_MS = 1400;
  var FIRST_IDLE_MAX_MS = 2400;
  var IDLE_MIN_MS = 2200;
  var IDLE_MAX_MS = 4800;

  // 51 exact 4-cell classic Tetris tetrominoes tiling LBR⅃ (204 cells, gravity-valid sequential order)
  // Format: [type, [[x,y], ...], pivotIdx, spawnDx, discreteRotSeq, spawnTimeSec]
  var RAW_PIECES = [
    ["T", [[0, 9], [1, 8], [1, 9], [2, 9]], 1, 1, [1, 0], 0.0],
    ["L", [[8, 9], [9, 9], [10, 8], [10, 9]], 1, 1, [3, 0], 0.219],
    ["L", [[21, 9], [22, 9], [23, 8], [23, 9]], 1, -2, [1, 0], 0.4454],
    ["J", [[25, 8], [25, 9], [26, 9], [27, 9]], 2, 2, [2, 1, 0], 0.6884],
    ["S", [[12, 9], [13, 8], [13, 9], [14, 8]], 1, -2, [3, 0], 0.9634],
    ["L", [[3, 9], [4, 9], [5, 8], [5, 9]], 1, -2, [1, 0], 1.199],
    ["T", [[28, 9], [29, 8], [29, 9], [30, 9]], 1, -1, [3, 0], 1.442],
    ["J", [[17, 9], [18, 7], [18, 8], [18, 9]], 2, 2, [2, 1, 0], 1.661],
    ["Z", [[11, 8], [11, 9], [12, 7], [12, 8]], 0, -2, [1, 0], 1.9211],
    ["Z", [[16, 8], [16, 9], [17, 7], [17, 8]], 0, 2, [3, 0], 2.1641],
    ["I", [[7, 6], [7, 7], [7, 8], [7, 9]], 1, 2, [1, 0], 2.3997],
    ["J", [[2, 7], [2, 8], [3, 8], [4, 8]], 2, -1, [3, 0], 2.6352],
    ["L", [[26, 8], [27, 8], [28, 7], [28, 8]], 1, 1, [1, 0], 2.8542],
    ["S", [[21, 8], [22, 7], [22, 8], [23, 7]], 1, -2, [2, 1, 0], 3.0732],
    ["O", [[8, 7], [8, 8], [9, 7], [9, 8]], 0, 2, [0], 3.3259],
    ["Z", [[0, 7], [0, 8], [1, 6], [1, 7]], 0, 2, [1, 0], 3.5369],
    ["O", [[13, 6], [13, 7], [14, 6], [14, 7]], 0, -2, [0], 3.7725],
    ["L", [[16, 6], [16, 7], [17, 6], [18, 6]], 2, 2, [2, 1, 0], 3.9761],
    ["I", [[30, 5], [30, 6], [30, 7], [30, 8]], 1, -2, [1, 0], 4.2213],
    ["T", [[21, 5], [21, 6], [21, 7], [22, 6]], 1, -2, [3, 0], 4.4494],
    ["Z", [[7, 5], [8, 5], [8, 6], [9, 6]], 1, 2, [1, 0], 4.6701],
    ["S", [[28, 5], [28, 6], [29, 6], [29, 7]], 1, 0, [3, 0], 4.8834],
    ["J", [[18, 5], [19, 5], [20, 5], [20, 6]], 1, 1, [1, 0], 5.0709],
    ["T", [[11, 5], [12, 4], [12, 5], [12, 6]], 0, -2, [2, 1, 0], 5.2676],
    ["S", [[1, 4], [1, 5], [2, 5], [2, 6]], 1, 0, [3, 0], 5.5054],
    ["O", [[16, 4], [16, 5], [17, 4], [17, 5]], 0, 2, [0], 5.6856],
    ["S", [[9, 5], [10, 4], [10, 5], [11, 4]], 1, 0, [3, 0], 5.8742],
    ["I", [[0, 3], [0, 4], [0, 5], [0, 6]], 1, 2, [2, 1, 0], 6.0469],
    ["I", [[18, 4], [19, 4], [20, 4], [21, 4]], 1, 0, [1, 0], 6.2699],
    ["Z", [[29, 4], [29, 5], [30, 3], [30, 4]], 0, -2, [3, 0], 6.4426],
    ["J", [[13, 3], [13, 4], [13, 5], [14, 3]], 1, -2, [1, 0], 6.6484],
    ["S", [[21, 2], [21, 3], [22, 3], [22, 4]], 1, -2, [3, 0], 6.8616],
    ["L", [[7, 4], [8, 4], [9, 3], [9, 4]], 1, 2, [1, 0], 7.06],
    ["T", [[1, 3], [2, 2], [2, 3], [2, 4]], 0, 0, [2, 1, 0], 7.2658],
    ["T", [[28, 2], [28, 3], [28, 4], [29, 3]], 1, 0, [3, 0], 7.4556],
    ["J", [[16, 2], [16, 3], [17, 3], [18, 3]], 2, 2, [1, 0], 7.6209],
    ["S", [[7, 3], [8, 2], [8, 3], [9, 2]], 1, 2, [3, 0], 7.8192],
    ["T", [[22, 2], [23, 1], [23, 2], [23, 3]], 0, -2, [2, 1, 0], 8.0102],
    ["L", [[11, 1], [12, 1], [12, 2], [12, 3]], 2, -2, [1, 0], 8.2257],
    ["Z", [[16, 1], [17, 1], [17, 2], [18, 2]], 1, 2, [3, 0], 8.4166],
    ["O", [[13, 1], [13, 2], [14, 1], [14, 2]], 0, -2, [0], 8.6001],
    ["O", [[0, 1], [0, 2], [1, 1], [1, 2]], 0, 2, [0], 8.7665],
    ["J", [[29, 2], [30, 0], [30, 1], [30, 2]], 2, -2, [1, 0], 8.9329],
    ["L", [[18, 1], [19, 1], [20, 0], [20, 1]], 1, 1, [2, 1, 0], 9.1164],
    ["T", [[8, 1], [9, 0], [9, 1], [10, 1]], 1, 1, [3, 0], 9.3153],
    ["O", [[21, 0], [21, 1], [22, 0], [22, 1]], 0, -2, [0], 9.4748],
    ["J", [[7, 0], [7, 1], [7, 2], [8, 0]], 1, 2, [3, 0], 9.6337],
    ["O", [[28, 0], [28, 1], [29, 0], [29, 1]], 0, 0, [0], 9.8172],
    ["J", [[0, 0], [1, 0], [2, 0], [2, 1]], 1, 1, [1, 0], 9.9431],
    ["I", [[16, 0], [17, 0], [18, 0], [19, 0]], 1, 2, [3, 0], 10.1026],
    ["I", [[10, 0], [11, 0], [12, 0], [13, 0]], 1, -2, [1, 0], 10.2712]
  ];

  // Authentic 1989 Game Boy (DMG) 8x8 monochrome pixel-art tiles
  var SHADES = {
    "0": "#FFFFFF",
    "1": "#C8CCC9",
    "2": "#666B68",
    "3": "#0A0F0C"
  };

  var GB_TILES = {
    O: [
      "33333333",
      "30000003",
      "30333303",
      "30300303",
      "30300303",
      "30333303",
      "30000003",
      "33333333"
    ],
    T: [
      "33333333",
      "30000023",
      "30111223",
      "30100123",
      "30101123",
      "30111223",
      "32222223",
      "33333333"
    ],
    S: [
      "33333333",
      "30011113",
      "30333313",
      "31300313",
      "31300323",
      "31333323",
      "31112223",
      "33333333"
    ],
    Z: [
      "33333333",
      "30122223",
      "31222223",
      "32233223",
      "32233223",
      "32222223",
      "32222223",
      "33333333"
    ],
    J: [
      "33333333",
      "30000023",
      "30222223",
      "30211223",
      "30211223",
      "30222223",
      "32222223",
      "33333333"
    ],
    L: [
      "33333333",
      "30011113",
      "30111123",
      "31111123",
      "31111123",
      "31111323",
      "31222223",
      "33333333"
    ],
    I_HL: [
      "33333333",
      "30000000",
      "30111111",
      "30111111",
      "30111111",
      "30111111",
      "32222222",
      "33333333"
    ],
    I_HM: [
      "33333333",
      "20000000",
      "21111111",
      "21111111",
      "21111111",
      "21111111",
      "22222222",
      "33333333"
    ],
    I_HR: [
      "33333333",
      "20000023",
      "21111123",
      "21111123",
      "21111123",
      "21111123",
      "22222223",
      "33333333"
    ]
  };

  function transpose8(mat) {
    var out = [];
    for (var c = 0; c < 8; c++) {
      var row = "";
      for (var r = 0; r < 8; r++) row += mat[r][c];
      out.push(row);
    }
    return out;
  }
  GB_TILES.I_VT = transpose8(GB_TILES.I_HL);
  GB_TILES.I_VM = transpose8(GB_TILES.I_HM);
  GB_TILES.I_VB = transpose8(GB_TILES.I_HR);

  function getTileKey(type, cells, idx) {
    if (type !== "I") return type;
    var minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (var i = 0; i < cells.length; i++) {
      if (cells[i][0] < minX) minX = cells[i][0];
      if (cells[i][0] > maxX) maxX = cells[i][0];
      if (cells[i][1] < minY) minY = cells[i][1];
      if (cells[i][1] > maxY) maxY = cells[i][1];
    }
    var c = cells[idx];
    if (minY === maxY) {
      if (c[0] === minX) return "I_HL";
      if (c[0] === maxX) return "I_HR";
      return "I_HM";
    }
    if (c[1] === minY) return "I_VT";
    if (c[1] === maxY) return "I_VB";
    return "I_VM";
  }

  function rot90Cells(cells, pivot, steps) {
    var px = pivot[0], py = pivot[1];
    var cur = cells.map(function (c) { return [c[0], c[1]]; });
    var n = ((steps % 4) + 4) % 4;
    for (var s = 0; s < n; s++) {
      cur = cur.map(function (c) {
        return [px - (c[1] - py), py + (c[0] - px)];
      });
    }
    return cur;
  }

  function buildSeqFrames(cells, pivot, dx0, rotSeq, topRows) {
    var firstRot = rot90Cells(cells, pivot, rotSeq[0]);
    var firstMinY = Infinity;
    for (var i = 0; i < firstRot.length; i++) {
      if (firstRot[i][1] < firstMinY) firstMinY = firstRot[i][1];
    }
    var curDy = -topRows - firstMinY;
    var curDx = dx0;
    var frames = [];
    var tAcc = 0;

    function emit(r, dx, dy, dur, phase) {
      var rc = rot90Cells(cells, pivot, r);
      frames.push({
        cells: rc.map(function (c) { return [c[0] + dx, c[1] + dy]; }),
        t0: tAcc,
        t1: tAcc + dur,
        phase: phase
      });
      tAcc += dur;
    }

    emit(rotSeq[0], curDx, curDy, ENTER_DUR, "enter");

    for (var ri = 1; ri < rotSeq.length; ri++) {
      var rNext = rotSeq[ri];
      curDy += 1;
      var rcNext = rot90Cells(cells, pivot, rNext);
      while (true) {
        var minN = Infinity, maxN = -Infinity;
        for (var k = 0; k < rcNext.length; k++) {
          var ny = rcNext[k][1] + curDy;
          if (ny < minN) minN = ny;
          if (ny > maxN) maxN = ny;
        }
        if (minN < -topRows) { curDy += 1; continue; }
        if (maxN >= 0) { curDy -= 1; continue; }
        break;
      }
      emit(rNext, curDx, curDy, ROT_DUR, "rotate");
    }

    while (curDx !== 0) {
      curDx += curDx > 0 ? -1 : 1;
      var maxYCur = -Infinity;
      for (var s = 0; s < cells.length; s++) {
        if (cells[s][1] + curDy > maxYCur) maxYCur = cells[s][1] + curDy;
      }
      if (maxYCur <= -4) curDy += 1;
      emit(0, curDx, curDy, SLIDE_DUR, "slide");
    }

    var totalRows = -curDy;
    var stepI = 0;
    while (curDy < 0) {
      curDy += 1;
      stepI += 1;
      if (curDy === 0) break;
      var frac = stepI / Math.max(1, totalRows);
      var dur = DROP_STEP_BASE * (1.15 - 0.55 * frac);
      emit(0, 0, curDy, dur, "drop");
    }

    return { frames: frames, totalDur: tAcc };
  }

  function renderTileBitmap(mat, sizePx) {
    var c = document.createElement("canvas");
    c.width = sizePx;
    c.height = sizePx;
    var g = c.getContext("2d");
    g.imageSmoothingEnabled = false;
    for (var py = 0; py < 8; py++) {
      var y0 = Math.round((py * sizePx) / 8);
      var y1 = Math.round(((py + 1) * sizePx) / 8);
      var h = y1 - y0;
      if (h <= 0) continue;
      var row = mat[py];
      for (var px = 0; px < 8; px++) {
        var x0 = Math.round((px * sizePx) / 8);
        var x1 = Math.round(((px + 1) * sizePx) / 8);
        var w = x1 - x0;
        if (w <= 0) continue;
        g.fillStyle = SHADES[row[px]];
        g.fillRect(x0, y0, w, h);
      }
    }
    return c;
  }

  var h1 = document.querySelector(".hero h1");
  var hero = document.querySelector(".hero");
  if (!h1 || !hero) return;

  var canvas = document.createElement("canvas");
  canvas.className = "tetris-hero-canvas";
  canvas.setAttribute("aria-hidden", "true");
  canvas.style.position = "absolute";
  canvas.style.left = "0";
  canvas.style.pointerEvents = "none";
  canvas.style.imageRendering = "pixelated";
  canvas.style.zIndex = "1";
  h1.style.cursor = "pointer";
  h1.title = "Click to replay";
  h1.appendChild(canvas);

  var ctx = canvas.getContext("2d");
  var tileCache = {};
  var pieces = [];
  var TOTAL_BUILD = 0;
  var geom = {
    dpr: 2,
    cellPhys: 32,
    topRows: 10,
    physW: 992,
    physH: 640
  };

  function rebuildPieces(topRows) {
    var tCursor = 0;
    pieces = RAW_PIECES.map(function (raw, id) {
      var type = raw[0];
      var cells = raw[1];
      var pivot = cells[raw[2]];
      var dx0 = raw[3];
      var rotSeq = raw[4];
      var tileKeys = [];
      var sumX = 0;
      for (var i = 0; i < cells.length; i++) {
        tileKeys.push(getTileKey(type, cells, i));
        sumX += cells[i][0] + 0.5;
      }
      var built = buildSeqFrames(cells, pivot, dx0, rotSeq, topRows);
      var spawn = tCursor;
      var land = spawn + built.totalDur;
      tCursor = land + 0.004;
      return {
        id: id,
        type: type,
        cells: cells,
        cx: sumX / cells.length,
        tileKeys: tileKeys,
        spawn: spawn,
        land: land,
        frames: built.frames
      };
    });
    TOTAL_BUILD = pieces[pieces.length - 1].land;
  }

  function layout() {
    // Clear previous explicit widths first so shrinking desktop -> mobile never locks layout viewport wide
    h1.style.width = "";
    h1.style.maxWidth = "100%";
    canvas.style.width = "0px";

    var dpr = Math.min(window.devicePixelRatio || 1, 3);
    var vw = Math.min(window.innerWidth || 500, document.documentElement.clientWidth || 500);
    var isMobile = vw <= 640;
    var maxAvailW = Math.max(200, vw - (isMobile ? 40 : 80));
    var heroW = Math.min(hero.clientWidth || maxAvailW, maxAvailW);
    // Match the monumental desktop (~510px wide) and full-width mobile LBR⅃ wordmark
    var targetCssW = isMobile ? heroW : Math.min(heroW, 520);
    var rawCellPhys = Math.floor((targetCssW * dpr) / GRID_W);
    var cellPhys = rawCellPhys >= 24 ? Math.floor(rawCellPhys / 8) * 8 : Math.max(8, rawCellPhys);
    var cellCss = cellPhys / dpr;

    var logoCssW = GRID_W * cellCss;
    var logoCssH = GRID_H * cellCss;

    // Keep h1 box matched cleanly to the Tetris LBR⅃ bounds (zero jump, tight click target)
    h1.style.width = Math.round(logoCssW) + "px";
    h1.style.height = Math.round(logoCssH) + "px";

    // Measure distance from the very top of the page down to the top of h1 so pieces drop from y = 0
    var rect = h1.getBoundingClientRect();
    var pageTopDist = Math.max(80, rect.top + window.scrollY);
    var topRows = Math.max(8, Math.ceil(pageTopDist / cellCss));
    var dropCssH = topRows * cellCss;

    canvas.style.left = "0px";
    canvas.style.top = Math.round(-dropCssH) + "px";
    canvas.style.width = logoCssW + "px";
    canvas.style.height = (dropCssH + logoCssH) + "px";

    geom.dpr = dpr;
    geom.cellPhys = cellPhys;
    geom.topRows = topRows;
    geom.physW = GRID_W * cellPhys;
    geom.physH = (topRows + GRID_H) * cellPhys;

    canvas.width = geom.physW;
    canvas.height = geom.physH;

    tileCache = {};
    var keys = Object.keys(GB_TILES);
    for (var i = 0; i < keys.length; i++) {
      tileCache[keys[i]] = renderTileBitmap(GB_TILES[keys[i]], cellPhys);
    }

    rebuildPieces(topRows);
  }

  function clamp01(v) {
    return v < 0 ? 0 : (v > 1 ? 1 : v);
  }

  function randRange(min, max) {
    return min + Math.random() * (max - min);
  }

  function smoothstep(v) {
    var f = clamp01(v);
    return f * f * (3 - 2 * f);
  }

  function fuseFactorAtX(gx, t) {
    if (t < TOTAL_BUILD + HOLD_BEFORE_FUSE) return 0;
    var waveElapsed = t - (TOTAL_BUILD + HOLD_BEFORE_FUSE);
    var wavePos = (waveElapsed / FUSE_DUR) * (GRID_W + 7);
    return smoothstep((wavePos - gx) / 6.5);
  }

  function pulseFuseForPiece(lp, pState) {
    var e = pState.elapsed;
    var band = 5.5;
    if (e < pState.revealDur) {
      var coordR = pState.revealDir === 1 ? lp.cx : (GRID_W - lp.cx);
      var effR = coordR + pState.revealJitter[lp.id];
      var waveR = -2.5 + (e / pState.revealDur) * (GRID_W + 5.0 + band);
      return 1 - smoothstep((waveR - effR) / band);
    }
    if (e < pState.revealDur + pState.holdDur) {
      return 0;
    }
    var e2 = e - pState.revealDur - pState.holdDur;
    var coordB = pState.refuseDir === 1 ? lp.cx : (GRID_W - lp.cx);
    var effB = coordB + pState.refuseJitter[lp.id];
    var waveB = -2.5 + (e2 / pState.refuseDur) * (GRID_W + 5.0 + band);
    return smoothstep((waveB - effB) / band);
  }

  function drawPulseFrame(pState) {
    var cell = geom.cellPhys;
    var oy = geom.topRows * cell;

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, geom.physW, geom.physH);

    for (var l = 0; l < pieces.length; l++) {
      var lp = pieces[l];
      var fuse = pState ? pulseFuseForPiece(lp, pState) : 1;
      for (var c = 0; c < lp.cells.length; c++) {
        var gx = lp.cells[c][0];
        var gy = lp.cells[c][1];
        var dx = gx * cell;
        var dy = oy + gy * cell;

        if (fuse >= 0.99) {
          ctx.fillStyle = "#0A0F0C";
          ctx.fillRect(dx, dy, cell, cell);
        } else {
          var bmp = tileCache[lp.tileKeys[c]];
          if (bmp) ctx.drawImage(bmp, dx, dy);
          if (fuse > 0.01) {
            ctx.fillStyle = "rgba(10,15,12," + fuse.toFixed(3) + ")";
            ctx.fillRect(dx, dy, cell, cell);
          }
        }
      }
    }
  }

  function getActiveFrame(p, t) {
    var rel = t - p.spawn;
    var frames = p.frames;
    for (var i = 0; i < frames.length; i++) {
      if (rel < frames[i].t1) return frames[i];
    }
    return frames[frames.length - 1];
  }

  function drawFrame(t) {
    var cell = geom.cellPhys;
    var oy = geom.topRows * cell;
    var dpr = geom.dpr;

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, geom.physW, geom.physH);

    var locked = [];
    var active = null;
    for (var i = 0; i < pieces.length; i++) {
      var p = pieces[i];
      if (t >= p.land) {
        locked.push(p);
      } else if (t >= p.spawn && active === null) {
        active = p;
      }
    }

    // Subtle stepped vertical trail behind the falling piece (only when dropping)
    if (active) {
      var af = getActiveFrame(active, t);
      if (af.phase === "drop") {
        var curCells = af.cells;
        var curSet = {};
        for (var ci = 0; ci < curCells.length; ci++) {
          curSet[curCells[ci][0] + "," + curCells[ci][1]] = true;
        }
        for (var tr = 1; tr <= 2; tr++) {
          ctx.fillStyle = tr === 1 ? "rgba(10,15,12,0.11)" : "rgba(10,15,12,0.045)";
          for (var tc = 0; tc < curCells.length; tc++) {
            var tx = curCells[tc][0];
            var ty = curCells[tc][1] - tr;
            if (ty < -geom.topRows || curSet[tx + "," + ty]) continue;
            ctx.fillRect(tx * cell, oy + ty * cell, cell, cell);
          }
        }
      }
    }

    // Locked pieces (1989 Game Boy monochrome tiles -> smooth left-to-right fuse to solid #0A0F0C)
    for (var l = 0; l < locked.length; l++) {
      var lp = locked[l];
      var age = t - lp.land;
      for (var c = 0; c < lp.cells.length; c++) {
        var gx = lp.cells[c][0];
        var gy = lp.cells[c][1];
        var dx = gx * cell;
        var dy = oy + gy * cell;
        var fuse = fuseFactorAtX(gx + 0.5, t);

        if (fuse >= 0.99) {
          ctx.fillStyle = "#0A0F0C";
          ctx.fillRect(dx, dy, cell, cell);
        } else {
          var bmp = tileCache[lp.tileKeys[c]];
          if (bmp) ctx.drawImage(bmp, dx, dy);
          if (fuse > 0.01) {
            ctx.fillStyle = "rgba(10,15,12," + fuse.toFixed(3) + ")";
            ctx.fillRect(dx, dy, cell, cell);
          }
        }

        if (age >= 0 && age < 0.05) {
          var fa = (1 - age / 0.05) * 0.42;
          ctx.fillStyle = "rgba(246,247,244," + fa.toFixed(3) + ")";
          ctx.fillRect(dx + dpr, dy + dpr, cell - dpr * 2, cell - dpr * 2);
        }
      }
    }

    // Single active falling piece
    if (active) {
      var frame = getActiveFrame(active, t);
      var fCells = frame.cells;
      for (var fc = 0; fc < fCells.length; fc++) {
        var fx = fCells[fc][0];
        var fy = fCells[fc][1];
        var tk = getTileKey(active.type, fCells, fc);
        var sprite = tileCache[tk];
        if (sprite) ctx.drawImage(sprite, fx * cell, oy + fy * cell);
      }
    }
  }

  var simTime = 0;
  var lastTs = null;
  var rafId = null;
  var pulseTimer = null;
  var pulseState = null;
  var phase = "build";
  var endTime = 0;

  function clearTimers() {
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    if (pulseTimer !== null) {
      clearTimeout(pulseTimer);
      pulseTimer = null;
    }
  }

  function makePieceJitter() {
    var arr = [];
    for (var i = 0; i < pieces.length; i++) {
      arr.push(randRange(-2.5, 2.5));
    }
    return arr;
  }

  function scheduleNextPulse(isFirst) {
    if (pulseTimer !== null) clearTimeout(pulseTimer);
    var minMs = isFirst ? FIRST_IDLE_MIN_MS : IDLE_MIN_MS;
    var maxMs = isFirst ? FIRST_IDLE_MAX_MS : IDLE_MAX_MS;
    var waitMs = Math.round(randRange(minMs, maxMs));
    pulseTimer = setTimeout(function () {
      pulseTimer = null;
      if (document.hidden) {
        scheduleNextPulse(false);
        return;
      }
      startPulse();
    }, waitMs);
  }

  function startPulse() {
    clearTimers();
    phase = "pulse";
    pulseState = {
      elapsed: 0,
      revealDur: randRange(0.4, 0.62),
      holdDur: randRange(1.0, 1.8),
      refuseDur: randRange(0.4, 0.62),
      revealDir: Math.random() < 0.5 ? 1 : -1,
      refuseDir: Math.random() < 0.5 ? 1 : -1,
      revealJitter: makePieceJitter(),
      refuseJitter: makePieceJitter()
    };
    pulseState.totalDur = pulseState.revealDur + pulseState.holdDur + pulseState.refuseDur;
    lastTs = null;
    rafId = requestAnimationFrame(tickPulse);
  }

  function tickPulse(ts) {
    if (lastTs === null) lastTs = ts;
    var dt = Math.min(0.05, Math.max(0, (ts - lastTs) / 1000));
    lastTs = ts;
    pulseState.elapsed += dt;
    if (pulseState.elapsed < pulseState.totalDur) {
      drawPulseFrame(pulseState);
      rafId = requestAnimationFrame(tickPulse);
    } else {
      pulseState = null;
      phase = "idle";
      rafId = null;
      drawPulseFrame(null);
      scheduleNextPulse(false);
    }
  }

  function startAnimation() {
    clearTimers();
    phase = "build";
    pulseState = null;
    simTime = 0;
    lastTs = null;
    endTime = TOTAL_BUILD + HOLD_BEFORE_FUSE + FUSE_DUR + LOCK_FLASH_DUR + 0.15;
    rafId = requestAnimationFrame(tickBuild);
  }

  function tickBuild(ts) {
    if (lastTs === null) lastTs = ts;
    var dt = Math.min(0.05, Math.max(0, (ts - lastTs) / 1000));
    lastTs = ts;
    simTime += dt;
    drawFrame(simTime);
    if (simTime < endTime) {
      rafId = requestAnimationFrame(tickBuild);
    } else {
      rafId = null;
      phase = "idle";
      drawPulseFrame(null);
      scheduleNextPulse(true);
    }
  }

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden && phase === "idle") {
      scheduleNextPulse(true);
    }
  });

  h1.addEventListener("click", function () {
    startAnimation();
  });

  var resizeTimer = null;
  var lastLayoutKey = "";
  function handleResize() {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      var key = Math.round(hero.clientWidth) + "x" + Math.round(window.innerWidth) + "@" + (window.devicePixelRatio || 1);
      if (key === lastLayoutKey) return;
      lastLayoutKey = key;
      layout();
      endTime = TOTAL_BUILD + HOLD_BEFORE_FUSE + FUSE_DUR + LOCK_FLASH_DUR + 0.15;
      if (phase === "idle") {
        drawPulseFrame(null);
      } else if (phase === "pulse" && pulseState) {
        drawPulseFrame(pulseState);
      } else {
        drawFrame(simTime);
      }
    }, 60);
  }
  window.addEventListener("resize", handleResize);
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", handleResize);
  }
  if (typeof ResizeObserver === "function") {
    var ro = new ResizeObserver(handleResize);
    ro.observe(hero);
  }

  layout();
  lastLayoutKey = Math.round(hero.clientWidth) + "x" + Math.round(window.innerWidth) + "@" + (window.devicePixelRatio || 1);
  startAnimation();
})();
