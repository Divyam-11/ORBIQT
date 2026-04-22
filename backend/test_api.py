from main import fetch_live_api_pass
try:
    df = fetch_live_api_pass()
    print("Success")
except Exception as e:
    import traceback
    traceback.print_exc()
