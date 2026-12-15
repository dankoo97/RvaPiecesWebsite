import { hangingKing } from './king-safety';

let config = {};
let selectedSquare = null;

const clickToMove = () =>  document.getElementById('id_click_to_move').checked;
const draggablePieces = () => document.getElementById('id_draggable_pieces').checked;

export function setConfig(options) {
    if (options.game) config.game = options.game;
    if (options.moveTextObj) config.moveTextObj = options.moveTextObj;
    if (options.headerObj) config.headerObj = options.headerObj;
    if (options.callback) config.callback = options.callback;
}

export function onDragStart (source, piece, position, orientation) {
    // Check if the game is over
    if (config.game.isGameOver() || !draggablePieces()) return false;

    // Check if the piece is a valid piece for the current turn
    if ((config.moveTextObj.getPly() % 2 === 0 && piece.search(/^b/) !== -1) || config.moveTextObj.getPly() % 2 === 1 && piece.search(/^w/) !== -1) {
        return false;
    }
}

export function onDrop (source, target) {
    let move = null;

    if (source === target) {
        setSelectedSquare(document.getElementsByClassName("square-"+source)[0]);
        return 'snapback';
    }

    try {
        // Prevent creating moves when the board does not appear at the most recent position
        const history = config.game.history({verbose:true});
        if (config.moveTextObj.getPly() === history.length){
            move = config.game.move({
                from: source,
                to: target,
                promotion: 'q'
            });
            clearKingWarning();
            // Recreating historical move
        } else if (history[config.moveTextObj.getPly()]?.from === source && history[config.moveTextObj.getPly()]?.to === target){
            config.moveTextObj.nextMove();
            config.callback();
            config.moveTextObj.updateMoveText();
            return;
        } else {
            return 'snapback';
        }

    } catch (e) {
        if (e.message.includes('Invalid move')) {
            warnIfKingHangs(source, target);
            return 'snapback';
        } else {
            throw e;
        }
    }

    if (config.game.isGameOver()) {
        if (config.game.isDraw()) {
            config.headerObj.updateHeader('Result', '1/2-1/2');
            if (config.game.isStalemate()) {
                config.headerObj.updateHeader('Termination', 'Stalemate');
            } else if (config.game.isThreefoldRepetition()) {
                config.headerObj.updateHeader('Termination', 'Threefold repetition');
            } else if (config.game.isDrawByFiftyMoves()) {
                config.headerObj.updateHeader('Termination', 'Draw by fifty moves');
            } else if (config.game.isInsufficientMaterial()) {
                config.headerObj.updateHeader('Termination', 'Insufficient material');
            }
        } else if (config.game.turn() === 'b') {
            config.headerObj.updateHeader('Result', '1-0');
        } else if (config.game.turn() === 'w') {
            config.headerObj.updateHeader('Result', '0-1');
        }
    }

    config.moveTextObj.nextMove();
    config.moveTextObj.updateMoveText(move);
    removeSelectedSquare();
    config.callback();
}

export function onSnapEnd () {
    config.callback(false);
}

function setSelectedSquare(square) {
    if (!clickToMove()) return;
    removeSelectedSquare();
    square.classList.add('selected-square');
    selectedSquare = square;
}

function removeSelectedSquare() {
    selectedSquare?.classList.remove('selected-square');
    selectedSquare = null;
}

// The square under a pointer, found by position: a touch keeps targeting the element it started on,
// and during a drag the piece following the finger covers the squares.
function squareAt(e) {
    for (const squareEl of document.querySelectorAll('#board .square-55d63')) {
        const r = squareEl.getBoundingClientRect();
        if (e.clientX >= r.left && e.clientX < r.right && e.clientY >= r.top && e.clientY < r.bottom) {
            return squareEl;
        }
    }
    return null;
}

function handleTap(squareEl) {
    if (selectedSquare && onDrop(selectedSquare.dataset.square, squareEl.dataset.square) !== 'snapback') {
        removeSelectedSquare();
    } else if (squareEl.children.length > 0) {
        setSelectedSquare(squareEl);
    }
    config.callback(true);
}

// pointerup rather than mouseup: the board cancels touchstart on pieces so dragging one doesn't scroll
// the page, which stops phones from sending the mouse events a tap normally produces.
let pointerDownSquare = null;
const boardEl = document.getElementById('board');
boardEl.addEventListener('pointerdown', (e) => {
    pointerDownSquare = squareAt(e);
});
boardEl.addEventListener('pointerup', (e) => {
    const squareEl = squareAt(e);
    const isTap = squareEl && squareEl === pointerDownSquare;
    pointerDownSquare = null;
    // A drag to another square is chessboard.js's to finish.
    if (!isTap) return;
    // Wait for the touchend/mouseup that follows. Redrawing the board now would detach the piece a
    // touch started on, so its touchend never reaches chessboard.js and the piece sticks to the finger.
    setTimeout(() => handleTap(squareEl), 0);
});

// Flash the king and whatever attacks it, and say why, when a move would leave the king in check.
// Other illegal moves just snap back.
const FLASH_MS = 1500;
const MESSAGE_MS = 4000;
let flashTimer = null;
let messageTimer = null;

function warnIfKingHangs(source, target) {
    const danger = hangingKing(config.game, source, target);
    if (!danger) return;

    const boardEl = document.getElementById('board');
    clearFlash();
    // Force a reflow so the animation restarts when the same squares flash twice in a row.
    void boardEl.offsetWidth;
    boardEl.querySelector(`[data-square="${danger.kingSquare}"]`)?.classList.add('king-danger');
    for (const square of danger.attackers) {
        boardEl.querySelector(`[data-square="${square}"]`)?.classList.add('king-attacker');
    }
    flashTimer = setTimeout(clearFlash, FLASH_MS);

    const feedback = document.getElementById('board-feedback');
    if (feedback) {
        clearTimeout(messageTimer);
        feedback.textContent = danger.message;
        messageTimer = setTimeout(() => { feedback.textContent = ''; }, MESSAGE_MS);
    }
    navigator.vibrate?.(80);
}

function clearFlash() {
    clearTimeout(flashTimer);
    document.querySelectorAll('#board .king-danger, #board .king-attacker').forEach((el) => {
        el.classList.remove('king-danger', 'king-attacker');
    });
}

// A legal move makes the warning stale.
function clearKingWarning() {
    clearFlash();
    clearTimeout(messageTimer);
    const feedback = document.getElementById('board-feedback');
    if (feedback) feedback.textContent = '';
}
