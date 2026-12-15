import { Chess } from 'chess.js';

const opponent = (color) => (color === 'w' ? 'b' : 'w');

// If from→to is illegal only because it would leave the mover's king in check, return the king's
// square (where it would stand) and the squares attacking it. Returns null for moves that are
// illegal for any other reason (the piece can't move like that, a square is blocked, ...),
// which just snap back.
export function hangingKing(game, from, to) {
    const fen = game.fen();
    const piece = game.get(from);
    if (!piece || piece.color !== game.turn()) return null;
    const enemy = opponent(piece.color);
    const [kingSquare] = game.findPiece({ type: 'k', color: piece.color });
    if (!kingSquare) return null;

    let attackers;
    if (piece.type === 'k') {
        // A king steps one square onto an empty or enemy square; castling is left alone.
        const df = Math.abs(from.charCodeAt(0) - to.charCodeAt(0));
        const dr = Math.abs(from[1] - to[1]);
        if (Math.max(df, dr) !== 1 || game.get(to)?.color === piece.color) return null;
        const after = new Chess(fen, { skipValidation: true });
        after.remove(from);
        after.remove(to);
        after.put(piece, to);
        attackers = after.attackers(to, enemy);
        if (!attackers.length) return null;
        return { kingSquare: to, attackers };
    }

    // Take the king off the board: if the move is legal then, the king was the only thing stopping it.
    const kingless = new Chess(fen, { skipValidation: true });
    kingless.remove(kingSquare);
    const move = kingless.moves({ square: from, verbose: true }).find((m) => m.to === to);
    if (!move) return null;
    kingless.move(move);
    kingless.put({ type: 'k', color: piece.color }, kingSquare);
    attackers = kingless.attackers(kingSquare, enemy);
    if (!attackers.length) return null;
    return { kingSquare, attackers };
}
