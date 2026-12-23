# sourced by prepare and cleanup, which delete only from a run folder whose marker names it and this checkout
marker=.verify-bakefile-run
repo=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)

refuse() {
    echo "verify-bakefile: refused, nothing changed: $1" >&2
    exit 1
}

# sets run to the physical path of $1 and owner to its marker text, and moves to the checkout: use only $run after this
resolve_run_folder() {
    case /$1/ in
        // | */../* | *'
'*) refuse "give a run folder, with no .. or newline in it" ;;
        //*) folder=$1 ;;
        *) folder=./$1 ;;
    esac
    name=
    if ! cd -P "$folder" 2>/dev/null; then
        name=/$(basename "$folder")
        cd -P "$(dirname "$folder")" 2>/dev/null || refuse "neither $1 nor its parent is a folder that opens"
    fi
    # $PWD, since $() would drop a newline that ends the name of a link's target
    run=${PWD%/}$name
    # -ef, since macOS lets the same folder be spelled in another case
    parent=$run
    while [ -n "$parent" ]; do
        [ ! "$parent" -ef "$repo" ] || refuse "the run folder must be outside the checkout"
        parent=${parent%/*}
    done
    cd "$repo"
    owner=$(printf '%s\n%s' "$run" "$repo")
}

require_marker() {
    [ -f "$run/$marker" ] || refuse "$run has no $marker file"
    recorded=$(cat "$run/$marker") || refuse "cannot read $run/$marker"
    [ "$recorded" = "$owner" ] || refuse "$run/$marker names another folder or checkout: ${recorded:-nothing}"
}
