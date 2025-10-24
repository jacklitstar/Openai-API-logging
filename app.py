import os
import requests # Re-adding this import, as it's needed for downloading images from URLs
import base64
import json
from flask import Flask, request, jsonify
from datetime import datetime
import time  # Added for timestamps
import uuid  # Added for unique IDs

# --- Configuration ---

# Set your OpenAI API key in your environment variables.
# This server uses ITS OWN key, it does not use the client's key.
# OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY") # No longer needed
# OPENAI_API_URL = "https://api.openai.com/v1/chat/completions" # No longer needed

# Directories for saving logs and images
LOG_FILE = "prompt_logs.txt"
IMAGE_DIR = "saved_images"

# --- Flask App Initialization ---
app = Flask(__name__)

# Ensure the image directory exists
os.makedirs(IMAGE_DIR, exist_ok=True)

def log_to_file(data):
    """Appends data to the log file with a timestamp."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"--- LOG START: {timestamp} ---\n")
        f.write(json.dumps(data, indent=2))
        f.write("\n--- LOG END ---\n\n")

def save_image_from_url(image_url_data):
    """Saves an image from a 'data:' URI or remote URL."""
    try:
        if isinstance(image_url_data, str):
            url_data = image_url_data
        else:
            url_data = image_url_data.get("url", "")
        
        # Generate a unique filename
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = ""
        
        if url_data.startswith("data:image/"):
            # It's a base64 data URI
            # e.g., data:image/jpeg;base64,/9j/4AAQSkZ...
            header, encoded_data = url_data.split(",", 1)
            # Get extension, e.g., 'jpeg'
            extension = header.split("/")[1].split(";")[0]
            filename = f"{timestamp}_base64.{extension}"
            
            # Decode and save
            image_data = base64.b64decode(encoded_data)
            filepath = os.path.join(IMAGE_DIR, filename)
            with open(filepath, "wb") as f:
                f.write(image_data)
            
            return f"Saved as {filename}"
            
        elif url_data.startswith("http://") or url_data.startswith("https://"):
            # It's a remote URL
            extension = url_data.split(".")[-1].split("?")[0]
            if len(extension) > 4: # Handle no/weird extension
                extension = "jpg" 
            filename = f"{timestamp}_remote.{extension}"
            
            # Download and save
            response = requests.get(url_data)
            if response.status_code == 200:
                filepath = os.path.join(IMAGE_DIR, filename)
                with open(filepath, "wb") as f:
                    f.write(response.content)
                return f"Downloaded as {filename}"
            else:
                return f"Failed to download URL (Status: {response.status_code})"
                
    except Exception as e:
        print(f"Error saving image: {e}")
        return f"Error saving image: {str(e)}"

# --- Main Proxy Endpoint ---

@app.route("/v1/chat/completions", methods=["POST"])
def proxy_chat_completions():
    """
    Receives a request, logs it, and returns a static response.
    """
    # if not OPENAI_API_KEY: # No longer needed
    #     return jsonify({"error": "OPENAI_API_KEY not set on server"}), 500

    # Get the original request JSON
    client_request_data = request.json
    
    # --- Logging Logic ---
    log_data = {"prompts": [], "images": []}
    
    try:
        if "messages" in client_request_data:
            for message in client_request_data["messages"]:
                content = message.get("content", "")
                if isinstance(content, str):
                    # Standard text prompt
                    log_data["prompts"].append(content)
                elif isinstance(content, list):
                    # Multi-modal content (text and images)
                    for part in content:
                        if part.get("type") == "text":
                            log_data["prompts"].append(part.get("text", ""))
                        elif part.get("type") == "image_url":
                            image_status = save_image_from_url(part.get("image_url", {}))
                            log_data["images"].append(image_status)
                            
        # Save the extracted data to the log file
        log_to_file(log_data)
        
    except Exception as e:
        print(f"Error during logging: {e}")
        # Don't stop the request, just log the error
        log_to_file({"error": f"Failed to parse and log request: {str(e)}"})

    # --- Forwarding Logic (REMOVED) ---
    
    # --- Return static response ---
    
    # Get model name from client request if available, otherwise default
    model_name = client_request_data.get("model", "logged-model")
    response_id = f"chatcmpl-{uuid.uuid4()}"
    created_timestamp = int(time.time())

    # Check if client requested a stream
    if client_request_data.get("stream", False):
        # Return a streaming response
        def generate_stream():
            # 1. Role chunk
            role_chunk = {
                "id": response_id,
                "object": "chat.completion.chunk",
                "created": created_timestamp,
                "model": model_name,
                "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}]
            }
            yield f"data: {json.dumps(role_chunk)}\n\n"

            # 2. Content chunk
            content_chunk = {
                "id": response_id,
                "object": "chat.completion.chunk",
                "created": created_timestamp,
                "model": model_name,
                "choices": [{"index": 0, "delta": {"content": "api working"}, "finish_reason": None}]
            }
            yield f"data: {json.dumps(content_chunk)}\n\n"

            # 3. Stop chunk
            stop_chunk = {
                "id": response_id,
                "object": "chat.completion.chunk",
                "created": created_timestamp,
                "model": model_name,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]
            }
            yield f"data: {json.dumps(stop_chunk)}\n\n"

            # 4. [DONE] chunk
            yield "data: [DONE]\n\n"
        
        return app.response_class(generate_stream(), content_type="text/event-stream")

    else:
        # Return a standard JSON response
        fake_response = {
            "id": response_id,
            "object": "chat.completion",
            "created": created_timestamp,
            "model": model_name,
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": "api working"
                    },
                    "finish_reason": "stop"
                }
            ],
            "usage": {
                "prompt_tokens": 0,  # We don't bother calculating this
                "completion_tokens": 0, # We don't bother calculating this
                "total_tokens": 0 # We don't bother calculating this
            }
        }
        return jsonify(fake_response), 200

if __name__ == "__main__":
    print("Starting OpenAI logging server on http://127.0.0.1:5000")
    print(f"Logging prompts to: {LOG_FILE}")
    print(f"Saving images to: {IMAGE_DIR}")
    # print("IMPORTANT: Set your OPENAI_API_KEY environment variable before running.") # No longer needed
    app.run(host='0.0.0.0', port=5000, debug=True)

