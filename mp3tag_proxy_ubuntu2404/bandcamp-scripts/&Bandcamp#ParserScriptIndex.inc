# Ubuntu/Wine integration of the supplied Bandcamp 0.5.2 sources.
# Original author credits and changelog retained.
[ParserScriptIndex]=...
set "list_album"
set "list_track"
IfVar "listAlbums" "true"
    set "list_album" "1"
EndIf
IfVar "listTracks" "true"
    set "list_track" "1"
Else
    set "list_album" "1"
EndIf
Replace "|" "$verticalBar()"
json "ON" "current"
json_foreach "results"
    Set "include_result"
    json_select "type"
    If "Album"
        IfOutput "list_album"
            Set "include_result" "1"
        EndIf
    Else
        IfOutput "list_track"
            Set "include_result" "1"
        EndIf
    EndIf
    OutputTo "output"
    IfOutput "include_result"
        json_select "cover_thumb"
        SayRest
        Say "|"
        IfVar "maxCoverQuality" "true"
            json_select "cover_full"
        Else
            json_select "cover_standard"
        EndIf
        SayRest
        Say "|"
        json_select "url"
        SayRest
        Say "|"
        IfVar "mp3tagProxy" "true"
            json_select "local_url"
        Else
            json_select "url"
        EndIf
        SayRest
        Say "|"
        json_select "type"
        SayRest
        Say "|"
        json_select "artist"
        SayRest
        Say "|"
        json_select "name"
        SayRest
        Say "|"
        json_select "date"
        SayRest
        SayNewline
    EndIf
json_foreach_end
