from flask import Flask, render_template, request
app = Flask(__name__)

 

@app.route("/")
def hello_world():
    return render_template("index.html")
    # return "<p>Hello, World!</p>"

@app.route("/product")
def product():
    return 'This is product page.'

@app.route("/information")
def information():
    return 'This is information page.'

if __name__ == "__main__":
     app.run(debug=True, port=8000)
    