#!/bin/bash

# --- Configuration ---
SRTLA_PORT=5000
LOCAL_SRT_PORT=6000
RELAY_PORT=7000
YOUTUBE_URL="rtmp://a.rtmp.youtube.com/live2"

# Get the directory where the script is located
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"

KEY_STORE="$SCRIPT_DIR/.stream_keys"
SOURCE_STORE="$SCRIPT_DIR/.stream_sources"
CONFIG_FILE="$SCRIPT_DIR/.belabox_last_config"
SPLASH_IMG="$SCRIPT_DIR/splash.jpg"

# Colors for better visibility
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Ensure store files exist
touch "$KEY_STORE"
touch "$SOURCE_STORE"

# --- Process Management ---
stop_all() {
    echo -e "${RED}Stopping all Belabox and FFmpeg services...${NC}"
    # Kill the watchdog if it exists
    [[ -n "$WATCHDOG_PID" ]] && kill -9 $WATCHDOG_PID 2>/dev/null
    pkill -9 -f srtla_rec 2>/dev/null
    pkill -9 -f "ffmpeg.*$LOCAL_SRT_PORT" 2>/dev/null
    pkill -9 -f "ffmpeg.*$YOUTUBE_URL" 2>/dev/null
    # Also kill any ffmpeg pushing to a raw RTMP URL
    pkill -9 -f "ffmpeg.*rtmp://" 2>/dev/null
    pkill -9 -f "python3.*stats_server.py" 2>/dev/null
    fuser -k -n udp $SRTLA_PORT 2>/dev/null 2>/dev/null
    fuser -k -n udp $LOCAL_SRT_PORT 2>/dev/null 2>/dev/null
    fuser -k -n udp $RELAY_PORT 2>/dev/null 2>/dev/null
}

# Support for manual stop command: ./Belabox.sh --stop
if [[ "$1" == "--stop" ]]; then
    stop_all
    exit 0
fi

# Emergency cleanup at startup
stop_all
sleep 1

# Ensure the key store file exists
touch "$KEY_STORE"

# --- Dependency Check ---
if ! command -v ffmpeg &> /dev/null; then
    echo -e "${RED}Error: ffmpeg not found. Please install ffmpeg to continue.${NC}"
    exit 1
fi

if ! command -v srtla_rec &> /dev/null; then
    echo -e "${YELLOW}Warning: srtla_rec not found in PATH.${NC}"
    if [[ -f "$SCRIPT_DIR/srtla_rec" ]]; then
        SRTLA_BIN="$SCRIPT_DIR/srtla_rec"
    elif [[ -f "$HOME/srtla/srtla_rec" ]]; then
        SRTLA_BIN="$HOME/srtla/srtla_rec"
    else
        echo -e "Please enter the full path to your srtla_rec binary:"
        read -p "> " SRTLA_BIN
        if [[ ! -f "$SRTLA_BIN" ]]; then
            echo -e "${RED}Error: Binary not found at $SRTLA_BIN. Exiting.${NC}"
            exit 1
        fi
    fi
else
    SRTLA_BIN="srtla_rec"
fi

# --- Functions ---

manage_storage() {
    while true; do
        echo -e "\n${YELLOW}--- Storage Management ---${NC}"
        echo "1) Manage YouTube Stream Keys"
        echo "2) Manage Multi-Stream Sources"
        echo "3) Back to main menu"
        read -p "Choice [1-3]: " manage_choice

        [[ "$manage_choice" == "3" ]] && return

        case $manage_choice in
            1) file="$KEY_STORE"; label="YouTube Stream Keys"; format="Name:Key" ;;
            2) file="$SOURCE_STORE"; label="Multi-Stream Sources"; format="Name:URL" ;;
            *) continue ;;
        esac

        while true; do
            echo -e "\n${YELLOW}--- $label ---${NC}"
            echo "1) View/Delete Existing"
            echo "2) Add New"
            echo "3) Back"
            read -p "Choice [1-3]: " sub_choice

            [[ "$sub_choice" == "3" ]] && break

            if [[ "$sub_choice" == "1" ]]; then
                items=()
                while IFS= read -r line || [[ -n "$line" ]]; do
                    [[ -n "$line" ]] && items+=("$line")
                done < "$file"

                if [ ${#items[@]} -eq 0 ]; then
                    echo -e "${RED}No items found.${NC}"
                    continue
                fi

                echo -e "\nSelect item to ${RED}DELETE${NC} (or 0 to cancel):"
                for i in "${!items[@]}"; do
                    echo "$((i+1))) ${items[$i]%%:*}"
                done
                read -p "Choice: " del_choice
                if [[ "$del_choice" =~ ^[0-9]+$ ]] && [[ "$del_choice" -ge 1 ]] && [[ "$del_choice" -le "${#items[@]}" ]]; then
                    INDEX=$((del_choice-1))
                    TARGET_NAME="${items[$INDEX]%%:*}"
                    grep -v "^$TARGET_NAME:" "$file" > "$file.tmp" && mv "$file.tmp" "$file"
                    echo -e "${GREEN}Deleted: $TARGET_NAME${NC}"
                fi
            elif [[ "$sub_choice" == "2" ]]; then
                read -p "Enter Name (e.g. Twitch): " new_name
                if [[ "$label" == *"Keys" ]]; then
                    read -p "Enter Stream Key: " new_val
                else
                    read -p "Enter Full RTMP URL: " new_val
                fi
                if [[ -n "$new_name" && -n "$new_val" ]]; then
                    echo "$new_name:$new_val" >> "$file"
                    echo -e "${GREEN}Added: $new_name${NC}"
                fi
            fi
        done
    done
}

save_config() {
    echo "LAST_KEY_NAME=\"$1\"" > "$CONFIG_FILE"
    echo "LAST_STREAM_KEY=\"$2\"" >> "$CONFIG_FILE"
    echo "LAST_MODE=\"$3\"" >> "$CONFIG_FILE"
    echo "LAST_OBS_TARGET=\"$4\"" >> "$CONFIG_FILE"
    echo "LAST_MULTI_TARGETS=\"$5\"" >> "$CONFIG_FILE"
}

load_config() {
    if [[ -f "$CONFIG_FILE" ]]; then
        source "$CONFIG_FILE"
        return 0
    fi
    return 1
}

cleanup() {
    stop_all
    exit 0
}

trap cleanup SIGINT SIGTERM

# --- Auto-start Logic ---
AUTO_START=false
if load_config; then
    echo -e "${YELLOW}--- Last Known Configuration ---${NC}"
    echo "Stream: $LAST_KEY_NAME"
    echo "Mode: $LAST_MODE"
    [[ "$LAST_MODE" == "OBS" ]] && echo "Target: $LAST_OBS_TARGET"
    [[ "$LAST_MODE" == "MULTI" ]] && echo "Multi-targets: $LAST_MULTI_TARGETS"
    echo -e ""
    
    if read -t 30 -p "Auto-starting in 30 seconds... (Press Enter to cancel) "; then
        echo -e "\n${YELLOW}Auto-start cancelled.${NC}"
        read -t 0.1 -N 255 2>/dev/null
    else
        echo -e "\n${GREEN}Auto-starting last configuration...${NC}"
        KEY_NAME="$LAST_KEY_NAME"
        STREAM_KEY="$LAST_STREAM_KEY"
        MODE="$LAST_MODE"
        OBS_TARGET="$LAST_OBS_TARGET"
        MULTI_TARGETS="$LAST_MULTI_TARGETS"
        AUTO_START=true
    fi
fi

if [[ "$AUTO_START" == "false" ]]; then
    while true; do
        echo -e "${GREEN}--- BELABOX to YouTube/OBS Bridge ---${NC}"

        # --- Mode Selection ---
        echo -e "\n${YELLOW}Select Destination Mode:${NC}"
        echo "1) FFMPEG (Direct to YouTube)"
        echo "2) OBS (Relay to OBS via SRT)"
        echo "3) MULTI (Send to multiple destinations)"
        echo "4) Manage Saved Keys/Sources"
        read -p "Choice [1-4]: " mode_choice

        if [[ "$mode_choice" == "4" ]]; then
            manage_storage
            continue
        fi

        if [[ "$mode_choice" == "2" ]]; then
        MODE="OBS"
        echo -e "\n${YELLOW}OBS Relay Setup:${NC}"
        echo "In this mode, the server will wait for OBS to connect to it."
        read -p "Enter the Port for OBS to connect to [Default: 7000]: " OBS_PORT
        OBS_PORT=${OBS_PORT:-7000}
        
        # Try to detect server IP
        SERVER_IP=$(hostname -I | awk '{print $1}')
        PUBLIC_IP=$(curl -s https://ifconfig.me || echo "SERVER_IP")
        
        OBS_TARGET="0.0.0.0:$OBS_PORT"
        KEY_NAME="OBS_Relay"
        STREAM_KEY="N/A"
        MULTI_TARGETS=""
        
        echo -e "\n${GREEN}--- OBS CONFIGURATION ---${NC}"
        echo "1. Open OBS -> Add Media Source"
        echo "2. Uncheck 'Local File'"
        echo "3. Input: srt://$PUBLIC_IP:$OBS_PORT"
        echo "4. (If on local network): srt://$SERVER_IP:$OBS_PORT"
        echo "--------------------------"
        read -p "Press Enter to continue..."
    elif [[ "$mode_choice" == "3" ]]; then
        MODE="MULTI"
        echo -e "\n${YELLOW}Multi-Stream Setup:${NC}"
        
        # Load saved sources
        saved_sources=()
        if [[ -f "$SOURCE_STORE" ]]; then
            while IFS= read -r line || [[ -n "$line" ]]; do
                [[ -n "$line" ]] && saved_sources+=("$line")
            done < "$SOURCE_STORE"
        fi

        echo "Saved Sources (Select multiple with spaces, e.g. 1 3):"
        for i in "${!saved_sources[@]}"; do
            echo "$((i+1))) ${saved_sources[$i]%%:*}"
        done
        echo "$(( ${#saved_sources[@]} + 1 ))) Add a new source"
        
        read -p "Selection: " -a source_choices
        
        MULTI_TARGETS=""
        SELECTED_NAMES=""
        
        for choice in "${source_choices[@]}"; do
            if [[ "$choice" -eq "$(( ${#saved_sources[@]} + 1 ))" ]]; then
                # Add new source(s)
                while true; do
                    echo -e "\n${YELLOW}--- Adding New Source ---${NC}"
                    read -p "Enter a name for this source (e.g. Twitch): " NEW_NAME
                    read -p "Enter full RTMP URL + Key: " NEW_URL
                    if [[ -n "$NEW_NAME" && -n "$NEW_URL" ]]; then
                        echo "$NEW_NAME:$NEW_URL" >> "$SOURCE_STORE"
                        [[ -z "$MULTI_TARGETS" ]] && MULTI_TARGETS="$NEW_URL" || MULTI_TARGETS="$MULTI_TARGETS|$NEW_URL"
                        [[ -z "$SELECTED_NAMES" ]] && SELECTED_NAMES="$NEW_NAME" || SELECTED_NAMES="$SELECTED_NAMES, $NEW_NAME"
                        echo -e "${GREEN}Added and selected: $NEW_NAME${NC}"
                    fi
                    read -p "Add another new source? [y/N]: " more_new
                    [[ ! "$more_new" =~ ^[Yy]$ ]] && break
                done
            elif [[ "$choice" =~ ^[0-9]+$ ]] && [[ "$choice" -ge 1 ]] && [[ "$choice" -le "${#saved_sources[@]}" ]]; then
                # Use existing source
                INDEX=$((choice-1))
                ENTRY="${saved_sources[$INDEX]}"
                NAME="${ENTRY%%:*}"
                URL="${ENTRY#*:}"
                [[ -z "$MULTI_TARGETS" ]] && MULTI_TARGETS="$URL" || MULTI_TARGETS="$MULTI_TARGETS|$URL"
                [[ -z "$SELECTED_NAMES" ]] && SELECTED_NAMES="$NAME" || SELECTED_NAMES="$SELECTED_NAMES, $NAME"
            fi
        done
        
        OBS_TARGET=""
        KEY_NAME="Multi: $SELECTED_NAMES"
        STREAM_KEY="N/A"
    else
        MODE="FFMPEG"
        OBS_TARGET=""
        MULTI_TARGETS=""
        
        # --- Key Selection Logic ---
        # Load existing keys into an array more robustly
        saved_keys=()
        if [[ -f "$KEY_STORE" ]]; then
            while IFS= read -r line || [[ -n "$line" ]]; do
                [[ -n "$line" ]] && saved_keys+=("$line")
            done < "$KEY_STORE"
        fi
        
        ADD_NEW=false
        if [ ${#saved_keys[@]} -gt 0 ]; then
            echo -e "\nSaved Stream Keys:"
            for i in "${!saved_keys[@]}"; do
                echo "$((i+1))) ${saved_keys[$i]%%:*}"
            done
            echo "$(( ${#saved_keys[@]} + 1 ))) Add a new stream key"

            read -p "Select a stream: " choice

            if [[ "$choice" =~ ^[0-9]+$ ]] && [[ "$choice" -ge 1 ]] && [[ "$choice" -le "${#saved_keys[@]}" ]]; then
                INDEX=$((choice-1))
                SELECTED_ENTRY="${saved_keys[$INDEX]}"
                KEY_NAME="${SELECTED_ENTRY%%:*}"
                STREAM_KEY="${SELECTED_ENTRY#*:}"
                ADD_NEW=false
            else
                ADD_NEW=true
            fi
        else
            ADD_NEW=true
        fi

        if [ "$ADD_NEW" = true ]; then
            read -p "Enter a name for this stream (e.g., MainChannel): " KEY_NAME
            read -p "Enter the YouTube Stream Key: " STREAM_KEY
            if [ -n "$KEY_NAME" ] && [ -n "$STREAM_KEY" ]; then
                echo "$KEY_NAME:$STREAM_KEY" >> "$KEY_STORE"
            else
                echo -e "${RED}Error: Name and Key are required.${NC}"
                exit 1
            fi
        fi
    fi

    # Save for next time
    save_config "$KEY_NAME" "$STREAM_KEY" "$MODE" "$OBS_TARGET" "$MULTI_TARGETS"
    break
done
fi

# --- Service Loop ---
echo -e "\n${GREEN}Starting persistent listener and web dashboard...${NC}"

# Clean up old logs
> /tmp/srtla_stats.log
> /tmp/ffmpeg_stats.log

# Start stats web server
(python3 "$SCRIPT_DIR/stats_server.py" > /tmp/stats_server_error.log 2>&1) &

# Start srtla_rec in a persistent background watchdog
# This keeps the connection to Belabox alive even if ffmpeg restarts
(
    while true; do
        $SRTLA_BIN $SRTLA_PORT 127.0.0.1 $LOCAL_SRT_PORT 2>&1 | tee -a /tmp/srtla_stats.log
        sleep 1
    done
) &
WATCHDOG_PID=$!

while true; do
    # 2. Destination Processing
    if [[ "$MODE" == "OBS" ]]; then
        # Extract port from OBS_TARGET (format is 0.0.0.0:PORT)
        RELAY_PORT=${OBS_TARGET#*:}
        
        # Display connection info again so it's visible while running
        PUBLIC_IP=$(curl -s https://ifconfig.me || echo "YOUR_SERVER_IP")
        echo -e "${GREEN}--- OBS CONNECTION INFO ---${NC}"
        echo -e "In OBS, use this Input: ${YELLOW}srt://$PUBLIC_IP:$RELAY_PORT${NC}"
        echo -e "---------------------------"
        
        ffmpeg -hide_banner -loglevel warning -stats -i "srt://127.0.0.1:$LOCAL_SRT_PORT?mode=listener&latency=200000" \
               -c copy -f mpegts "srt://0.0.0.0:$RELAY_PORT?mode=listener&latency=200000" 2>&1 | tee -a /tmp/ffmpeg_stats.log
    elif [[ "$MODE" == "MULTI" ]]; then
        echo -e "${YELLOW}[MULTI]${NC} Pushing to multiple destinations..."
        
        # Split targets by pipe
        IFS='|' read -ra TARGET_ARRAY <<< "$MULTI_TARGETS"
        
        # Build the ffmpeg command array safely
        FFMPEG_ARGS=(-hide_banner -loglevel warning -stats -i "srt://127.0.0.1:$LOCAL_SRT_PORT?mode=listener&latency=2000000")
        for target in "${TARGET_ARRAY[@]}"; do
            echo -e "  -> Target: ${GREEN}$target${NC}"
            FFMPEG_ARGS+=(-c copy -f flv "$target")
        done
        
        ffmpeg "${FFMPEG_ARGS[@]}" 2>&1 | tee -a /tmp/ffmpeg_stats.log
    else
        echo -e "${YELLOW}[FFMPEG]${NC} Point your Belabox app to Port ${SRTLA_PORT} (SRTLA)."
        echo -e "${GREEN}Pushing live to YouTube... (Press Ctrl+C to stop)${NC}"
        # Direct FFMPEG mode
        ffmpeg -hide_banner -loglevel warning -stats -i "srt://127.0.0.1:$LOCAL_SRT_PORT?mode=listener&latency=2000000" \
               -c copy -f flv "$YOUTUBE_URL/$STREAM_KEY" 2>&1 | tee -a /tmp/ffmpeg_stats.log
    fi

    echo -e "${RED}Stream interrupted. Reconnecting in 1 seconds...${NC}"
    sleep 1
done
