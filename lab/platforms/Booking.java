import com.sun.net.httpserver.HttpServer;
import java.net.HttpURLConnection;
import java.net.InetSocketAddress;
import java.net.URI;
import java.util.concurrent.Executors;
import java.util.logging.Logger;

/** Books a seat and asks the mail service to send the ticket. A ticket that was not mailed is still booked. Version 2 waits for a lock on every booking. */
public class Booking {
    public static void main(String[] a) throws Exception {
        Logger log = Logger.getLogger("booking");
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", Integer.parseInt(System.getenv("PORT"))), 0);
        server.setExecutor(Executors.newFixedThreadPool(16));
        server.createContext("/book", x -> {
            if ("2".equals(System.getenv("VERSION"))) try { Thread.sleep(900); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            HttpURLConnection c = (HttpURLConnection) URI.create(System.getenv("NEXT_URL") + "/mail").toURL().openConnection();
            c.setRequestMethod("POST");
            c.setConnectTimeout(3000);
            c.setReadTimeout(3000);
            try {
                if (c.getResponseCode() >= 500) log.warning("the ticket was not mailed");
                else log.info("seat booked");
            } catch (java.io.IOException e) {
                log.warning("the mail service does not answer");
            }
            x.sendResponseHeaders(200, 2);
            x.getResponseBody().write("ok".getBytes());
            x.close();
        });
        server.start();
    }
}
