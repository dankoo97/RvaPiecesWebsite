import { Chess } from 'chess.js';
import {
    headerConfig,
    standardHeaders,
    createHeader,
    updateHeaderRow,
    updateHeadersFromPgn,
    setCallback as setHeaderCallback,
} from './pgn-header-configs';
import {
    clearMoveList,
    getPly,
    nextMove,
    prevMove,
    setPly,
    toEnd,
    toStart,
    updateMoveText,
    setCallback as setMoveTextCallback,
    setClickMoveFromListFn,
    undoLastMove, setDeleteMoveFromListFn, setCurrentPositionCls,
} from './pgn-move-text';
import { onDragStart, onDrop, onSnapEnd, setConfig as setBoardEventConfig } from './board-events';

let board = null;
let game = new Chess();
const $pgn = $('#id_pgn');
const $board = $('#board');
const tagContainer = document.getElementById('tag-container');
const nextMoveButton = document.getElementById('next-move');
const previousMoveButton = document.getElementById('previous-move');

// Game logic
function updateStatus (updateBoard = true) {
    // Headers
    let rowValues = tagContainer.querySelectorAll(".tag-row");
    for (const row of rowValues) {
        const key = row.querySelector(".tag-key").value;
        const value = row.querySelector(".tag-value").value;
        const config = headerConfig[key] || {type: 'text', label: key, placeholder: ""};
        if (!(key && value)) continue;
        game.setHeader(key, config.validate ? config.validate(value) : value);
    }

    // Update displayed board
    if (updateBoard) {
        board.position(game.history({verbose:true})[getPly()]?.before || game.fen(), false)
    }

    // Update board manip buttons
    nextMoveButton.disabled = getPly() === game.history().length;
    previousMoveButton.disabled = getPly() === 0;

    setCurrentPositionCls();
    highlightLastMove();
    // Update hidden pgn value
    $pgn.val(game.pgn());
}

function undoMove () {
    if (getPly() === 0) return;
    game.undo();
    undoLastMove();
    updateStatus();
}

function showPgnFeedback (message) {
    const feedback = document.getElementById('pgn-feedback');
    feedback.textContent = message;
    feedback.classList.toggle('d-none', !message);
    if (message) feedback.scrollIntoView({block: 'nearest', behavior: 'smooth'});
}

// Returns the PGN that chess.js accepts (as-is, or with comments stripped), or null.
function parseablePgn (pgn) {
    for (const candidate of [pgn, pgn.replace(/(\{[^}]*\})+/g, '')]) {
        try {
            new Chess().loadPgn(candidate);
            return candidate;
        } catch (e) {
            // try the next candidate
        }
    }
    return null;
}

function generateFromPgn(pgn) {
    const validPgn = pgn && pgn.trim() ? parseablePgn(pgn) : null;
    if (validPgn === null) {
        showPgnFeedback("Couldn't read that PGN. Check that it's a complete game and try again.");
        return false;
    }
    showPgnFeedback('');
    // Load into the existing game object: the board and move list modules hold a reference to it.
    game.loadPgn(validPgn);
    clearMoveList();
    updateHeadersFromPgn(game.getHeaders());
    updateMoveText(...game.history({verbose:true}));
    setPly(game.history().length);
    updateStatus();
    return true;
}

function createCommonHeaders () {
    standardHeaders.forEach(h => {
        createHeader(h);
    });

    // We can generate some defaults based on event info
    let event_name = $board.data('event-name');
    let event_location = $board.data('event-location');
    updateHeader('Event', event_name);
    updateHeader('Site', event_location);
    const easternDateParts = new Intl.DateTimeFormat('en-US', {
        timeZone: 'America/New_York',
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
    }).formatToParts(new Date(Date.now()));
    const easternDate = Object.fromEntries(
        easternDateParts
            .filter(part => ['year', 'month', 'day'].includes(part.type))
            .map(part => [part.type, part.value])
    );
    updateHeader('Date', `${easternDate.year}.${easternDate.month}.${easternDate.day}`);
}

function updateHeader (key, value) {
    if (!value) {
        game.removeHeader(key);
        return;
    }
    game.setHeader(key, value);
    updateHeaderRow(key, value);
}

// Tint the squares the move leading to the shown position came from and went to.
// chessboard.js rebuilds the squares on resize and flip, so this runs after those too.
function highlightLastMove () {
    const boardEl = document.getElementById('board');
    boardEl.querySelectorAll('.last-move').forEach(el => el.classList.remove('last-move'));
    const lastMove = game.history({verbose: true})[getPly() - 1];
    if (!lastMove) return;
    for (const square of [lastMove.from, lastMove.to]) {
        boardEl.querySelector(`[data-square="${square}"]`)?.classList.add('last-move');
    }
}

function resizeBoard () {
    if (!board) return;
    board.resize();
    highlightLastMove();
}

window.addEventListener('resize', resizeBoard);
window.addEventListener('orientationchange', resizeBoard);

document.getElementById('add-header-button').onclick = () => {
    createHeader();
}

// Board manipulation buttons
document.getElementById('to-start').onclick = () => {
    toStart();
    updateStatus();
    updateMoveText();
}

document.getElementById('to-end').onclick = () => {
    toEnd();
    updateStatus();
    updateMoveText();
}

nextMoveButton.onclick = () => {
    nextMove();
    updateStatus();
    updateMoveText();
}

previousMoveButton.onclick = () => {
    prevMove();
    updateStatus();
    updateMoveText();
}

document.getElementById('flip-board').onclick = () => {
    board.flip();
    highlightLastMove();
}

document.getElementById('undo-move').onclick = () => {
    undoMove();
}

document.getElementById('board-settings-button').onclick = () => {
    $('#board-settings-modal').modal('show');
}

// Pgn manipulation buttons
document.getElementById('upload-pgn').onclick = () => {
    let fileInput = document.createElement('input');
    fileInput.type = 'file';
    fileInput.accept = '.pgn';
    fileInput.addEventListener('input', () => {
        const file = fileInput.files?.[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = (e) => {
            generateFromPgn(e.target.result);
        };
        reader.readAsText(file);
    });

    fileInput.click();
};

const pasteModalEl = document.getElementById('paste-pgn-modal');
const pasteTextarea = document.getElementById('paste-pgn-text');

function openPasteModal () {
    pasteTextarea.value = '';
    bootstrap.Modal.getOrCreateInstance(pasteModalEl).show();
}

pasteModalEl.addEventListener('shown.bs.modal', () => pasteTextarea.focus());

document.getElementById('paste-pgn-load').onclick = () => {
    if (generateFromPgn(pasteTextarea.value)) {
        bootstrap.Modal.getOrCreateInstance(pasteModalEl).hide();
    }
};

document.getElementById('paste-pgn').onclick = async () => {
    // Many phone browsers (and Firefox) don't let pages read the clipboard,
    // so fall back to a box the player can paste into themselves.
    let text = '';
    try {
        text = await navigator.clipboard.readText();
    } catch (err) {
        // fall through to the paste box
    }
    if (text && text.trim()) {
        generateFromPgn(text);
    } else {
        openPasteModal();
    }
}

document.getElementById('copy-pgn').onclick = async () => {
    try {
        await navigator.clipboard.writeText(game.pgn());
        showPgnFeedback('');
    } catch (err) {
        showPgnFeedback("Couldn't copy to the clipboard in this browser.");
    }
}

document.getElementById('clear-pgn').onclick = () => {
    game.reset();
    board.position(game.fen());
    tagContainer.querySelectorAll('.tag-row').forEach(row => {row.remove()});
    clearMoveList();
    createCommonHeaders();
    showPgnFeedback('');
    updateStatus();
}

document.addEventListener("DOMContentLoaded", () => {
    const form = document.querySelector('form');
    if (!form) return;
    form.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && event.target.tagName !== "TEXTAREA") {
            event.preventDefault();
        }
    });

    form.addEventListener("submit", (event) => {
        const moveCount = game.history().length;

        if (moveCount < 10) {
            const confirmed = confirm(`This game has less than 10 moves. Are you sure you want to submit?`);

            if (!confirmed) {
                event.preventDefault();
            }
        }

    });
});

document.addEventListener('DOMContentLoaded', () => {
    const boardWrapper = document.getElementById('board-wrapper');
    const boardEl = document.getElementById('board');
    if (!boardWrapper) return;

    const observer = new ResizeObserver(() => {
        resizeBoard();
    })

    observer.observe(boardWrapper);

    // One finger on a piece drags it, so keep the page still. Anywhere else on the board the page
    // scrolls as usual: the board fills most of a phone screen, and taps on empty squares still work.
    let draggingPiece = false;
    boardEl.addEventListener('touchstart', (event) => {
        draggingPiece = event.touches.length === 1 && !!event.target.closest('.piece-417db');
        if (draggingPiece) {
            event.preventDefault();
        }
    }, { passive: false });

    boardEl.addEventListener('touchmove', (event) => {
        if (draggingPiece && event.touches.length === 1) {
            event.preventDefault();
        }
    }, { passive: false });
});

document.addEventListener('keydown', (event) => {
    // Leave arrow keys alone while the player is typing or using a dropdown.
    const target = event.target;
    if (target.closest?.('input, textarea, select, [contenteditable="true"], .modal')) return;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;

    switch (event.key) {
        case "ArrowRight":
            nextMoveButton.click();
            event.preventDefault();
            break;
        case "ArrowLeft":
            previousMoveButton.click();
            event.preventDefault();
            break;
        case "ArrowUp":
            document.getElementById('to-start').click();
            event.preventDefault();
            break;
        case "ArrowDown":
            document.getElementById('to-end').click();
            event.preventDefault();
            break;
    }
});

// Only rendered when the event has a Discord channel.
const discordAccordion = document.getElementById('share-to-discord-accordion')
if (discordAccordion) {
    discordAccordion.addEventListener('show.bs.collapse', (e) => {
        document.getElementById('id_share_to_discord').value = "True"
        document.getElementById('share-to-discord-icon').classList.remove('bi-x-lg')
        document.getElementById('share-to-discord-icon').classList.add('bi-check-lg')
    });

    discordAccordion.addEventListener('hide.bs.collapse', (e) => {
        document.getElementById('id_share_to_discord').value = "False"
        document.getElementById('share-to-discord-icon').classList.remove('bi-check-lg')
        document.getElementById('share-to-discord-icon').classList.add('bi-x-lg')
    });
}

let pieceBaseUrl = $board.data('piece-url')
// Google api will add extraneous query parameters which chessboardjs does not expect
if (pieceBaseUrl) {
    pieceBaseUrl = pieceBaseUrl.split('?')[0];
}

game = new Chess();
setHeaderCallback(updateStatus);
setMoveTextCallback(updateStatus);
setClickMoveFromListFn('go-to')
setDeleteMoveFromListFn(() => {game.undo();})
board = Chessboard('board', {
    draggable: document.getElementById('id_draggable_pieces').checked,
    position: 'start',
    onDragStart: onDragStart,
    onDrop: onDrop,
    onSnapEnd: onSnapEnd,
    pieceTheme: pieceBaseUrl + '{piece}.png',
});

setBoardEventConfig({
    game,
    moveTextObj: {
        ply: 0,
        getPly: getPly,
        nextMove: nextMove,
        updateMoveText: updateMoveText,
    },
    headerObj: {
        updateHeader: updateHeader,
    },
    callback: updateStatus,
});

// If the server sent the form back (e.g. Lichess rejected the game), restore the submitted game.
const submittedPgn = $pgn.val();

createCommonHeaders();
resizeBoard();
updateStatus();

if (submittedPgn) {
    generateFromPgn(submittedPgn);
}
